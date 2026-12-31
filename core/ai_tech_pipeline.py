"""Multi-Agent Pipeline for WEEKLY AI TECHNOLOGY BRIEF:
- Desk Reporter Agent 1: AI 기술 영상 데스크 에이전트 (YouTube + X technical lectures/demos/deep-dives)
- Desk Reporter Agent 2: AI 기술 논문 데스크 에이전트 (Hugging Face Daily Papers + arXiv, <=1,000 chars)
- Chief Editor Agent: AI 기술 총괄 편집장 에이전트 (evaluates, rejects non-technical/overlap, ranks & places by importance)
"""

from __future__ import annotations

import json
import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional

import httpx
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from core.ai_tech_models import (
    AITechBriefConfig,
    AITechBriefEdition,
    AITechVideoArticle,
    CuratedPaper,
    DeskFunnelReport,
    DiscoveredPaper,
    DroppedTechItem,
)
from core.editorial_models import DiscoveredVideo, SectionAgentConfig
from core.gemini_cost_config import (
    build_youtube_video_part,
    get_editor_model,
    routine_generate_config,
)
from core.gemini_summarizer import _fetch_transcript_text
from core.models import KeyTopic
from core.newspaper_summarizer import normalize_timestamp
from core.youtube_discovery import YouTubeDiscoveryEngine
from core.token_tracker import record_token_usage

logger = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))

X_STATUS_URL_RE = re.compile(r"https?://(?:x|twitter)\.com/([A-Za-z0-9_]{1,25})/status/(\d+)")
ARXIV_ID_RE = re.compile(r"(\d{4}\.\d{4,5})(?:v\d+)?")

FRONTIER_ORGS_LOWER = (
    "openai",
    "anthropic",
    "deepmind",
    "google",
    "xai",
    "meta",
    "nvidia",
    "microsoft",
    "stanford",
    "berkeley",
    "mit",
    "cmu",
    "allenai",
    "deepseek",
    "qwen",
    "alibaba",
    "bytedance",
    "mistral",
    "cohere",
    "apple",
)


# ---------------------------------------------------------------------------
# Structured LLM Schemas (Reporter Agents + Editor-in-Chief Agent)
# ---------------------------------------------------------------------------


class SelectedVideoLLM(BaseModel):
    video_id: str = Field(description="선별된 기술 영상의 정확한 video_id")
    speaker_or_institution: str = Field(description="핵심 연사명 또는 소속 기관명 (예: 'Andrej Karpathy', 'Demis Hassabis · Google DeepMind')")
    impact_score: int = Field(ge=1, le=100, description="기술적 심도·엔지니어링 가치 점수")
    selection_reason: str = Field(description="기술적 관점에서 이 영상을 선별한 이유 (한국어 1문장, 35~85자)")


class VideoSelectionLLM(BaseModel):
    video_desk_brief: str = Field(description="이번 주 프론티어 AI 기술 영상 데스크 동향 요약 (한국어 2문장, 100~200자)")
    selected_videos: list[SelectedVideoLLM] = Field(description="순수 AI 기술·강의·아키텍처·데모 중심으로 선별된 영상 목록")


class VideoArticleDraftLLM(BaseModel):
    headline: str = Field(description="FT 스타일 한국어 신문 기사 헤드라인 (18~38자, 핵심 기술 논지 중심)")
    subheadline: str = Field(description="헤드라인을 보완하는 1문장 부제 (40~80자)")
    executive_summary: str = Field(description="핵심 기술 원리·아키텍처·엔지니어링 근거·시사점을 담은 2~3문장 리드 요약 (150~260자)")
    key_topics: list[KeyTopic] = Field(description="영상 주요 기술 논점 3~5개 (타임스탬프 'MM:SS' 또는 'HH:MM:SS'와 간결한 한국어 요약)")
    keywords: list[str] = Field(description="핵심 기술 키워드 2~4개 (짧은 한국어/영문 태그)")
    key_takeaway: str = Field(description="AI 엔지니어·연구자가 반드시 챙겨야 할 핵심 기술 시사점 1문장 (40~90자)")


class SelectedPaperLLM(BaseModel):
    arxiv_id: str = Field(description="선별된 논문의 정확한 arxiv_id")
    impact_score: int = Field(ge=1, le=100, description="연구의 기술적 파급력·독창성·실무 활용도 점수")


class PaperSelectionLLM(BaseModel):
    paper_desk_brief: str = Field(description="이번 주 AI 연구 논문 데스크 동향 요약 (한국어 2문장, 100~200자)")
    selected_papers: list[SelectedPaperLLM] = Field(description="기술적 임팩트가 높은 순으로 정렬된 선별 논문 목록")


class PaperSummaryLLM(BaseModel):
    title_ko: str = Field(description="논문의 핵심 내용을 명확히 전달하는 한국어 제목 (20~55자)")
    affiliation: str = Field(description="주요 소속 기관 (예: 'Google DeepMind', 'Anthropic', 'Stanford University' 등, 불명확하면 빈 문자열)")
    category: Literal[
        "LLM·추론",
        "AI 에이전트",
        "멀티모달",
        "학습·최적화",
        "아키텍처·효율화",
        "안전·정렬",
        "코드·SW",
        "로보틱스",
    ] = Field(description="가장 적합한 AI 세부 연구 분야")
    one_line_takeaway: str = Field(description="이 논문의 핵심 기술적 의의를 한 문장으로 압축 (45~90자)")
    summary_ko: str = Field(
        description=(
            "한국어 심층 논문 요약 (반드시 공백 포함 600자~920자, 절대 1000자를 초과하지 말 것). "
            "① 연구 배경 및 기존 한계, ② 제안한 핵심 방법론/아키텍처, ③ 주요 실험 결과·벤치마크 성과, "
            "④ 실무 및 프론티어 AI 생태계 시사점을 논리적으로 서술."
        )
    )
    key_contributions: list[str] = Field(description="핵심 기여 사항 2~3개 (각 30~75자 한국어 1줄)")
    keywords: list[str] = Field(
        description="키워드 필터링에 사용할 핵심 태그 3~5개 (예: 'LLM 추론', 'AI 에이전트', '강화학습(RL)', '멀티모달', '효율화·경량화', '안전성·정렬', '코드 생성', '벤치마크', '월드모델')"
    )


class EditorVideoDecisionLLM(BaseModel):
    video_id: str
    decision: Literal["approve", "drop"]
    authority_tier: Literal["S", "A", "B"] = "A"
    speaker_or_institution: str = ""
    editor_score: int = Field(default=85, ge=1, le=100)
    editor_note: str = Field(description="승인 시 편집장 한줄평 (40~90자), 탈락 시 탈락 사유")
    drop_category: Literal[
        "non_technical",
        "unverified_source",
        "duplicate",
        "overlap",
        "lower_impact",
        "quota",
    ] = "lower_impact"


class EditorPaperDecisionLLM(BaseModel):
    arxiv_id: str
    decision: Literal["approve", "drop"]
    editor_score: int = Field(default=85, ge=1, le=100)
    editor_note: str = Field(description="승인 시 편집장 한줄평 (40~90자), 탈락 시 탈락 사유")
    drop_category: Literal[
        "non_technical",
        "unverified_source",
        "duplicate",
        "overlap",
        "lower_impact",
        "quota",
    ] = "lower_impact"


class AITechEditorReviewLLM(BaseModel):
    """Structured final editorial decision from AI Tech Editor-in-Chief."""

    edition_headline: str = Field(description="이번 주 WEEKLY AI TECHNOLOGY BRIEF 전체를 관통하는 메인 헤드라인 (24~52자)")
    editors_note: str = Field(description="영상 데스크와 논문 데스크의 핵심 기술 흐름을 연결하는 편집장 주간 사설 (3~4문장, 220~360자)")
    coordination_summary: str = Field(description="편집회의 조율 요약: 비기술 영상 배제, 중요도 재배치, 영상-논문 연계 기준 (1~2문장, 80~180자)")
    cross_themes: list[str] = Field(description="이번 주 기술 영상과 논문을 관통하는 핵심 기술 테마 4~6개")
    video_decisions: list[EditorVideoDecisionLLM] = Field(description="제출된 모든 영상에 대한 승인/탈락 심사 결과 (중요도 높은 순)")
    paper_decisions: list[EditorPaperDecisionLLM] = Field(description="제출된 모든 논문에 대한 승인/탈락 심사 결과 (중요도 높은 순)")


# ---------------------------------------------------------------------------
# Helpers & Caches
# ---------------------------------------------------------------------------


def _format_duration_label(seconds: int) -> str:
    if seconds <= 0:
        return "00:00"
    hours, rem = divmod(seconds, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def _enforce_max_chars(text: str, limit: int = 1000) -> str:
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if len(clean) <= limit:
        return clean
    truncated = clean[: limit - 1]
    for sep in (". ", "다. ", "요. ", "니다.", "다.", "."):
        idx = truncated.rfind(sep)
        if idx >= int(limit * 0.65):
            return truncated[: idx + len(sep)].strip()
    return truncated.rstrip() + "…"


class VideoDraftCache:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._records: dict[str, AITechVideoArticle] = {}

    def load(self) -> None:
        if not self.path.exists():
            self._records = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._records = {k: AITechVideoArticle.model_validate(v) for k, v in raw.items()}
        except Exception as exc:
            logger.warning("Failed to load AI video cache (%s); starting empty.", exc)
            self._records = {}

    def get(self, video_id: str) -> Optional[AITechVideoArticle]:
        return self._records.get(video_id)

    def put(self, item: AITechVideoArticle) -> None:
        self._records[item.video_id] = item

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {k: v.model_dump(mode="json") for k, v in self._records.items()}
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


class PaperSummaryCache:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._records: dict[str, CuratedPaper] = {}

    def load(self) -> None:
        if not self.path.exists():
            self._records = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._records = {k: CuratedPaper.model_validate(v) for k, v in raw.items()}
        except Exception as exc:
            logger.warning("Failed to load AI paper cache (%s); starting empty.", exc)
            self._records = {}

    def get(self, arxiv_id: str) -> Optional[CuratedPaper]:
        return self._records.get(arxiv_id)

    def put(self, item: CuratedPaper) -> None:
        self._records[item.arxiv_id] = item

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {k: v.model_dump(mode="json") for k, v in self._records.items()}
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# X (Twitter) Technical Video & Lecture Discovery Engine
# ---------------------------------------------------------------------------


class XVideoDiscoveryEngine:
    """Discovers technical AI lectures, demos & video posts on X (Twitter) from frontier labs & speakers."""

    def __init__(
        self,
        gemini_client: genai.Client,
        gemini_model: str = "gemini-2.5-flash",
        x_bearer_token: str = "",
    ) -> None:
        self.client = gemini_client
        self.model = gemini_model
        self.x_bearer_token = (x_bearer_token or "").strip()

    @staticmethod
    def _parse_fuzzy_date(raw: str, fallback: datetime) -> datetime:
        s = (raw or "").strip()
        for fmt in ("%Y-%m-%d", "%Y.%m.%d", "%B %d, %Y", "%b %d, %Y", "%Y-%m", "%B %Y", "%b %Y"):
            try:
                dt = datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
                return dt
            except ValueError:
                continue
        return fallback

    def _discover_via_x_api(
        self,
        handles: list[tuple[str, str]],
        published_after: datetime,
    ) -> list[DiscoveredVideo]:
        if not self.x_bearer_token or not handles:
            return []
        handle_labels = {h.lower(): label or f"@{h}" for h, label in handles}
        results: list[DiscoveredVideo] = []
        headers = {"Authorization": f"Bearer {self.x_bearer_token}"}
        start_time = published_after.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        for i in range(0, len(handles), 6):
            chunk = handles[i : i + 6]
            from_clause = " OR ".join(f"from:{h}" for h, _ in chunk)
            query = f"({from_clause}) has:videos -is:retweet"
            try:
                with httpx.Client(timeout=20.0) as http:
                    resp = http.get(
                        "https://api.twitter.com/2/tweets/search/recent",
                        headers=headers,
                        params={
                            "query": query,
                            "start_time": start_time,
                            "max_results": 20,
                            "tweet.fields": "created_at,public_metrics,author_id,text",
                            "expansions": "author_id,attachments.media_keys",
                            "user.fields": "username,name",
                            "media.fields": "preview_image_url,duration_ms,type",
                        },
                    )
                if resp.status_code != 200:
                    logger.warning("X API v2 returned %s", resp.status_code)
                    continue
                data = resp.json()
                users = {u["id"]: u for u in data.get("includes", {}).get("users", [])}
                for tw in data.get("data", []):
                    tid = tw.get("id", "")
                    text = (tw.get("text") or "").strip()
                    author = users.get(tw.get("author_id", ""), {})
                    username = author.get("username", "x")
                    name = author.get("name", f"@{username}")
                    try:
                        pub_dt = datetime.fromisoformat((tw.get("created_at") or "").replace("Z", "+00:00"))
                    except ValueError:
                        pub_dt = datetime.now(timezone.utc)
                    metrics = tw.get("public_metrics", {})
                    title = text.splitlines()[0][:120] if text else f"{name} X Technical Video"
                    results.append(
                        DiscoveredVideo(
                            video_id=f"x_{tid}",
                            title=title,
                            url=f"https://x.com/{username}/status/{tid}",
                            channel_name=f"{name} (@{username})",
                            channel_id=f"x_{username.lower()}",
                            published_at=pub_dt,
                            description=text[:1500],
                            duration_seconds=0,
                            view_count=int(metrics.get("impression_count") or 0),
                            like_count=int(metrics.get("like_count") or 0),
                            comment_count=int(metrics.get("reply_count") or 0),
                            discovery_source="x_api",
                            discovery_query=query,
                            authority_type="authority_channel",
                            authority_match=f"X 공식 계정: {handle_labels.get(username.lower(), '@' + username)}",
                        )
                    )
            except Exception as exc:
                logger.warning("X API v2 batch failed: %s", exc)
        return results

    def _run_grounded_x_query(
        self,
        query: str,
        handle_map: dict[str, str],
        published_after: datetime,
        max_age_days: int = 45,
    ) -> list[DiscoveredVideo]:
        now_utc = datetime.now(timezone.utc)
        month_year = now_utc.strftime("%B %Y")
        search_prompt = (
            f"Search Google for: {query}\n"
            f"List up to 5 real x.com status URLs (https://x.com/<handle>/status/<id>) from {month_year} or recent weeks "
            f"about AI technical lectures, tutorials, architecture deep-dives, coding/agent demos, or model technical launches. "
            f"For each item, clearly write the full URL, handle, title, brief technical summary, and date."
        )
        try:
            # Pass 1: Natural-language grounded search (much higher recall than forcing JSON in grounded call)
            search_resp = self.client.models.generate_content(
                model=self.model,
                contents=search_prompt,
                config=types.GenerateContentConfig(
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                    temperature=0.1,
                ),
            )
            record_token_usage(
                project="Youtube-Curation-weekly",
                stage="ai_tech_x_search_grounding",
                model=self.model,
                response=search_resp,
                input_mode="grounding",
            )
            grounded_text = (search_resp.text or "").strip()
            if not X_STATUS_URL_RE.search(grounded_text):
                return []

            # Pass 2: Extract structured JSON strictly from the grounded text (zero hallucination)
            extract_prompt = (
                "Extract ONLY the x.com status URLs that literally appear in the text below into a JSON array of objects "
                "with keys: handle, title, summary, url, published_date (YYYY-MM-DD or Month YYYY). "
                "Do not add or modify any URL.\n\n"
                f"--- TEXT ---\n{grounded_text}"
            )
            ext_resp = self.client.models.generate_content(
                model=self.model,
                contents=extract_prompt,
                config=routine_generate_config(
                    response_mime_type="application/json",
                    temperature=0.0,
                ),
            )
            record_token_usage(
                project="Youtube-Curation-weekly",
                stage="ai_tech_x_extract",
                model=self.model,
                response=ext_resp,
                input_mode="text",
            )
            raw_json = (ext_resp.text or "").strip()
            items = json.loads(raw_json)
            if not isinstance(items, list):
                return []

            results: list[DiscoveredVideo] = []
            seen: set[str] = set()
            min_date = min(published_after, now_utc - timedelta(days=max_age_days))

            for item in items:
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url") or "").strip()
                um = X_STATUS_URL_RE.match(url)
                if not um:
                    continue
                handle_found, status_id = um.group(1), um.group(2)
                if handle_found.lower() not in handle_map or status_id in seen:
                    continue
                # Double-check the status_id literally appeared in Pass 1 grounded output
                if status_id not in grounded_text:
                    continue
                seen.add(status_id)

                pub_dt = self._parse_fuzzy_date(str(item.get("published_date") or ""), now_utc)
                if pub_dt < min_date:
                    continue

                title = str(item.get("title") or "").strip() or f"@{handle_found} X Technical Video"
                summary = str(item.get("summary") or "").strip()
                results.append(
                    DiscoveredVideo(
                        video_id=f"x_{status_id}",
                        title=title[:160],
                        url=f"https://x.com/{handle_found}/status/{status_id}",
                        channel_name=handle_map[handle_found.lower()],
                        channel_id=f"x_{handle_found.lower()}",
                        published_at=pub_dt,
                        description=summary[:1500],
                        duration_seconds=0,
                        view_count=0,
                        like_count=0,
                        comment_count=0,
                        discovery_source="x_search_grounding",
                        discovery_query=query[:80],
                        authority_type="authority_channel",
                        authority_match=f"X 공식 기술 영상: {handle_map[handle_found.lower()]}",
                    )
                )
            return results
        except Exception as exc:
            logger.warning("X grounded query failed (%s): %s", query[:40], exc)
            return []

    def discover(
        self,
        handles: list[tuple[str, str]],
        published_after: datetime,
    ) -> list[DiscoveredVideo]:
        if self.x_bearer_token:
            hits = self._discover_via_x_api(handles, published_after)
            if hits:
                logger.info("[X Discovery] Found %d technical video post(s) via X API v2.", len(hits))
                return hits

        handle_map = {h.lower(): label or f"@{h}" for h, label in handles}
        year_month = datetime.now(timezone.utc).strftime("%Y")
        queries = [
            f"site:x.com (xai OR AnthropicAI OR OpenAI OR GoogleDeepMind) (video OR demo OR launch OR engineering OR coding OR reasoning) {year_month}",
            f"site:x.com (karpathy OR AndrewYNg OR demishassabis OR ilyasut OR geoffreyhinton OR ylecun OR JeffDean OR DrJimFan) (video OR lecture OR tutorial OR talk OR demo) {year_month}",
        ]
        merged: dict[str, DiscoveredVideo] = {}
        for q in queries:
            for item in self._run_grounded_x_query(q, handle_map, published_after):
                if item.video_id not in merged:
                    merged[item.video_id] = item
        hits = list(merged.values())
        logger.info("[X Discovery] Found %d verified X technical video post(s) via Search Grounding.", len(hits))
        return hits


# ---------------------------------------------------------------------------
# AI Research Paper Discovery Engine (Hugging Face Daily Papers + arXiv)
# ---------------------------------------------------------------------------


class PaperDiscoveryEngine:
    def __init__(self, timeout_seconds: float = 20.0) -> None:
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def _normalize_arxiv_id(raw: str) -> str:
        m = ARXIV_ID_RE.search(raw or "")
        return m.group(1) if m else (raw or "").strip()

    def _fetch_hf_daily_papers(self, published_after: datetime, max_results: int = 50) -> list[DiscoveredPaper]:
        papers: list[DiscoveredPaper] = []
        try:
            with httpx.Client(timeout=self.timeout_seconds, follow_redirects=True) as client:
                resp = client.get("https://huggingface.co/api/daily_papers")
                resp.raise_for_status()
                items = resp.json()
        except Exception as exc:
            logger.warning("Hugging Face Daily Papers fetch failed: %s", exc)
            return []

        for item in items[:max_results]:
            paper = item.get("paper") or {}
            arxiv_id = self._normalize_arxiv_id(paper.get("id") or "")
            title = (item.get("title") or paper.get("title") or "").strip()
            abstract = (item.get("summary") or paper.get("summary") or "").strip()
            if not arxiv_id or not title:
                continue
            pub_raw = paper.get("submittedOnDailyAt") or item.get("publishedAt") or paper.get("publishedAt") or ""
            try:
                pub_dt = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                if pub_dt.tzinfo is None:
                    pub_dt = pub_dt.replace(tzinfo=timezone.utc)
            except ValueError:
                pub_dt = datetime.now(timezone.utc)
            if pub_dt < published_after - timedelta(days=3):
                continue
            authors = [
                (a.get("name") or "").strip()
                for a in (paper.get("authors") or [])
                if isinstance(a, dict) and (a.get("name") or "").strip()
            ]
            org = item.get("organization") or paper.get("organization") or {}
            affiliation = (org.get("fullname") or org.get("name") or "").strip() if isinstance(org, dict) else ""
            papers.append(
                DiscoveredPaper(
                    arxiv_id=arxiv_id,
                    title=re.sub(r"\s+", " ", title),
                    authors=authors[:12],
                    affiliation=affiliation,
                    abstract=re.sub(r"\s+", " ", abstract)[:2500],
                    published_at=pub_dt,
                    arxiv_url=f"https://arxiv.org/abs/{arxiv_id}",
                    pdf_url=f"https://arxiv.org/pdf/{arxiv_id}.pdf",
                    project_url=(paper.get("projectPage") or "").strip(),
                    github_url=(paper.get("githubRepo") or "").strip(),
                    categories=[],
                    upvotes=int(paper.get("upvotes") or 0),
                    github_stars=int(paper.get("githubStars") or 0),
                    source="huggingface",
                )
            )
        logger.info("[Paper Discovery] Fetched %d paper(s) from Hugging Face Daily Papers.", len(papers))
        return papers

    def _fetch_arxiv_papers(
        self,
        categories: list[str],
        published_after: datetime,
        max_results: int = 35,
    ) -> list[DiscoveredPaper]:
        cat_query = "+OR+".join(f"cat:{c}" for c in categories)
        url = (
            f"https://export.arxiv.org/api/query?"
            f"search_query={cat_query}&sortBy=submittedDate&sortOrder=descending&max_results={max_results}"
        )
        try:
            with httpx.Client(timeout=self.timeout_seconds, follow_redirects=True) as client:
                resp = client.get(url)
                resp.raise_for_status()
                xml_text = resp.text
        except Exception as exc:
            logger.warning("arXiv API fetch failed: %s", exc)
            return []

        ns = {"atom": "http://www.w3.org/2005/Atom"}
        papers: list[DiscoveredPaper] = []
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as exc:
            logger.warning("arXiv XML parse failed: %s", exc)
            return []

        for entry in root.findall("atom:entry", ns):
            arxiv_id = self._normalize_arxiv_id((entry.findtext("atom:id", default="", namespaces=ns) or "").strip())
            title = re.sub(r"\s+", " ", (entry.findtext("atom:title", default="", namespaces=ns) or "").strip())
            abstract = re.sub(r"\s+", " ", (entry.findtext("atom:summary", default="", namespaces=ns) or "").strip())
            pub_raw = (entry.findtext("atom:published", default="", namespaces=ns) or "").strip()
            if not arxiv_id or not title:
                continue
            try:
                pub_dt = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                if pub_dt.tzinfo is None:
                    pub_dt = pub_dt.replace(tzinfo=timezone.utc)
            except ValueError:
                pub_dt = datetime.now(timezone.utc)
            if pub_dt < published_after - timedelta(days=3):
                continue
            authors = [
                (a.findtext("atom:name", default="", namespaces=ns) or "").strip()
                for a in entry.findall("atom:author", ns)
            ]
            authors = [a for a in authors if a]
            cats = [
                (c.attrib.get("term") or "").strip()
                for c in entry.findall("atom:category", ns)
                if c.attrib.get("term")
            ]
            papers.append(
                DiscoveredPaper(
                    arxiv_id=arxiv_id,
                    title=title,
                    authors=authors[:12],
                    affiliation="",
                    abstract=abstract[:2500],
                    published_at=pub_dt,
                    arxiv_url=f"https://arxiv.org/abs/{arxiv_id}",
                    pdf_url=f"https://arxiv.org/pdf/{arxiv_id}.pdf",
                    categories=cats[:5],
                    upvotes=0,
                    source="arxiv",
                )
            )
        logger.info("[Paper Discovery] Fetched %d paper(s) from arXiv API.", len(papers))
        return papers

    def discover(
        self,
        categories: list[str],
        published_after: datetime,
        hf_max_results: int = 50,
        arxiv_max_results: int = 35,
    ) -> list[DiscoveredPaper]:
        hf_papers = self._fetch_hf_daily_papers(published_after, max_results=hf_max_results)
        arxiv_papers = self._fetch_arxiv_papers(categories, published_after, max_results=arxiv_max_results)

        merged: dict[str, DiscoveredPaper] = {}
        for p in hf_papers:
            merged[p.arxiv_id] = p
        for p in arxiv_papers:
            if p.arxiv_id in merged:
                existing = merged[p.arxiv_id]
                existing.source = "both"
                if not existing.categories and p.categories:
                    existing.categories = p.categories
                if not existing.abstract and p.abstract:
                    existing.abstract = p.abstract
            else:
                merged[p.arxiv_id] = p

        def _score(p: DiscoveredPaper) -> tuple[int, int, int, float]:
            src_bonus = 2 if p.source in {"huggingface", "both"} else 1
            aff_lower = (p.affiliation + " " + p.abstract[:250]).lower()
            org_bonus = 1 if any(org in aff_lower for org in FRONTIER_ORGS_LOWER) else 0
            return (src_bonus, p.upvotes + (10 if org_bonus else 0), p.github_stars, p.published_at.timestamp())

        ranked = sorted(merged.values(), key=_score, reverse=True)
        logger.info("[Paper Discovery] Merged %d unique AI paper candidate(s).", len(ranked))
        return ranked[:45]


# ---------------------------------------------------------------------------
# Multi-Agent Weekly AI Technology Brief Pipeline (2 Desks + Editor-in-Chief)
# ---------------------------------------------------------------------------


class AITechBriefAgent:
    """Orchestrates 2 Desk Reporter Agents (AI Tech Videos + AI Tech Papers)
    followed by the AI Tech Editor-in-Chief Agent for final evaluation & placement.
    """

    def __init__(
        self,
        config: AITechBriefConfig,
        youtube_api_key: str,
        gemini_api_key: str,
        gemini_model: str = "gemini-2.5-flash",
        x_bearer_token: str = "",
    ) -> None:
        clean_gemini = (gemini_api_key or "").strip()
        if not clean_gemini or clean_gemini == "your_gemini_api_key_here":
            raise ValueError("Valid GEMINI_API_KEY is required.")
        self.config = config
        self.client = genai.Client(api_key=clean_gemini)
        self.model = gemini_model
        self.editor_model = get_editor_model(fallback=gemini_model)
        self.yt_discovery = YouTubeDiscoveryEngine(youtube_api_key=youtube_api_key)
        self.x_discovery = XVideoDiscoveryEngine(
            gemini_client=self.client,
            gemini_model=gemini_model,
            x_bearer_token=x_bearer_token,
        )
        self.paper_discovery = PaperDiscoveryEngine()

    def _build_section_proxy(self) -> SectionAgentConfig:
        vd = self.config.video_desk
        return SectionAgentConfig(
            id="ai_tech_videos",
            section_name="AI 기술 영상",
            section_name_en="AI TECHNICAL VIDEOS",
            accent_color=self.config.accent_color,
            agent_name=vd.agent_name,
            enabled=True,
            target_picks=vd.target_picks,
            min_duration_seconds=vd.min_duration_seconds,
            max_candidates=vd.max_candidates,
            require_authority_match=vd.require_authority_match,
            persona=vd.persona,
            selection_criteria=vd.selection_criteria,
            authority_channels=vd.authority_channels,
            authority_speakers=vd.authority_speakers,
            search_queries=vd.search_queries,
        )

    # --- Desk 1: AI Technical Video Reporter Agent ---
    def _select_videos(self, candidates: list[DiscoveredVideo]) -> VideoSelectionLLM:
        if not candidates:
            return VideoSelectionLLM(
                video_desk_brief="이번 주 수집된 프론티어 AI 기술 영상 후보가 없습니다.",
                selected_videos=[],
            )
        lines: list[str] = []
        for idx, v in enumerate(candidates, start=1):
            platform = "X" if v.video_id.startswith("x_") else "YouTube"
            pub_str = v.published_at.astimezone(KST).strftime("%Y-%m-%d")
            dur_str = _format_duration_label(v.duration_seconds)
            desc = v.description.replace("\n", " ").strip()[:240]
            lines.append(
                f"{idx}. video_id={v.video_id} | 플랫폼={platform} | 채널={v.channel_name} | "
                f"권위검증={v.authority_match} | 발행={pub_str} | 길이={dur_str}\n"
                f"   제목: {v.title}\n"
                f"   설명: {desc}"
            )

        target_n = min(self.config.video_desk.target_picks, len(candidates))
        prompt = (
            f"{self.config.video_desk.persona}\n\n"
            f"당신은 [{self.config.video_desk.agent_name}]입니다.\n"
            f"아래 YouTube 및 X에서 수집된 후보 {len(candidates)}개 중, 편집장에게 제출할 "
            f"**순수 AI 기술·아키텍처·강의·엔지니어링 데모 영상** 최대 {target_n}개를 선별하세요.\n\n"
            f"[선별 기준]\n{self.config.video_desk.selection_criteria}\n\n"
            f"[엄격한 배제 기준]\n"
            f"- AI 종말론/파국 경고(existential risk/doom), AI 규제·국제조약·정치 인터뷰, 단순 투자/주가/기업 홍보 토크는 반드시 제외하세요.\n"
            f"- X(Twitter) 공식 계정에서 올라온 기술 데모/강의/신모델 기술 발표 영상이 있다면 적극적으로 포함하세요.\n"
            f"- 반드시 아래 목록에 있는 정확한 video_id만 선택하세요.\n\n"
            f"--- 후보 영상 목록 ---\n" + "\n".join(lines)
        )
        resp = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=routine_generate_config(
                response_mime_type="application/json",
                response_schema=VideoSelectionLLM,
                temperature=0.2,
            ),
        )
        record_token_usage(
            project="Youtube-Curation-weekly",
            stage="ai_tech_video_select",
            model=self.model,
            response=resp,
            input_mode="text",
        )
        if resp.parsed is None:
            raise ValueError("Empty video selection response from Gemini.")
        return resp.parsed

    def _build_video_prompt(self, video: DiscoveredVideo) -> str:
        platform_label = "X (Twitter)" if video.video_id.startswith("x_") else "YouTube"
        return (
            f"{self.config.video_desk.persona}\n\n"
            f"당신은 [WEEKLY AI TECHNOLOGY BRIEF]의 {self.config.video_desk.agent_name}입니다.\n"
            f"아래 선별된 AI 기술 영상을 분석하여 엔지니어와 연구자 관점의 밀도 높은 한국어 기술 기사 초안을 작성하세요.\n"
            f"- 플랫폼: {platform_label}\n"
            f"- 채널/계정: {video.channel_name}\n"
            f"- 원본 제목: {video.title}\n"
            f"- 길이: {_format_duration_label(video.duration_seconds)} | URL: {video.url}\n\n"
            f"[작성 규칙]\n"
            f"1. headline: 핵심 기술 혁신·아키텍처·엔지니어링 논지가 드러나는 한국어 헤드라인 (18~38자).\n"
            f"2. subheadline: 헤드라인을 보완하는 기술적 부제 1문장 (40~80자).\n"
            f"3. executive_summary: 핵심 기술 원리·알고리즘·벤치마크·구현 시사점을 담은 2~3문장 리드 요약 (150~260자).\n"
            f"4. key_topics: 핵심 기술 논점 3~5개 (타임스탬프 'MM:SS' 또는 'HH:MM:SS'와 간결한 한국어 요약).\n"
            f"5. keywords: 기술 필터링용 핵심 키워드 2~4개.\n"
            f"6. key_takeaway: 실무자·연구자가 반드시 기억해야 할 핵심 기술 시사점 1문장 (40~90자).\n"
        )

    def _draft_video_article(self, video: DiscoveredVideo, sel: SelectedVideoLLM) -> AITechVideoArticle:
        is_x = video.video_id.startswith("x_")
        article: Optional[VideoArticleDraftLLM] = None

        if not is_x:
            transcript = _fetch_transcript_text(video.video_id)
            if transcript:
                try:
                    logger.info("[AI Tech Video Desk] Drafting [%s] %s via transcript (%d chars)", video.channel_name, video.video_id, len(transcript))
                    resp = self.client.models.generate_content(
                        model=self.model,
                        contents=f"{self._build_video_prompt(video)}\n--- 영상 자막 (타임스탬프 포함) ---\n{transcript}",
                        config=routine_generate_config(
                            response_mime_type="application/json",
                            response_schema=VideoArticleDraftLLM,
                            temperature=0.25,
                        ),
                    )
                    record_token_usage(
                        project="Youtube-Curation-weekly",
                        stage="ai_tech_video_draft",
                        model=self.model,
                        response=resp,
                        input_mode="transcript",
                    )
                    article = resp.parsed
                except Exception as exc:
                    logger.warning("[AI Tech Video Desk] Transcript failed for %s: %s", video.video_id, exc)

            if article is None:
                try:
                    resp = self.client.models.generate_content(
                        model=self.model,
                        contents=[
                            build_youtube_video_part(video.url),
                            self._build_video_prompt(video),
                        ],
                        config=routine_generate_config(
                            response_mime_type="application/json",
                            response_schema=VideoArticleDraftLLM,
                            temperature=0.25,
                            low_media_resolution=True,
                        ),
                    )
                    record_token_usage(
                        project="Youtube-Curation-weekly",
                        stage="ai_tech_video_draft",
                        model=self.model,
                        response=resp,
                        input_mode="video_url",
                    )
                    article = resp.parsed
                except Exception as exc:
                    logger.warning("[AI Tech Video Desk] URL draft failed for %s: %s", video.video_id, exc)

        if article is None:
            fallback_prompt = (
                f"{self._build_video_prompt(video)}\n"
                f"--- 메타데이터 기반 기술 요약 ---\n"
                f"제목: {video.title}\n설명/본문: {video.description or '(설명 없음)'}"
            )
            resp = self.client.models.generate_content(
                model=self.model,
                contents=fallback_prompt,
                config=routine_generate_config(
                    response_mime_type="application/json",
                    response_schema=VideoArticleDraftLLM,
                    temperature=0.25,
                ),
            )
            record_token_usage(
                project="Youtube-Curation-weekly",
                stage="ai_tech_video_draft_fallback",
                model=self.model,
                response=resp,
                input_mode="text",
            )
            article = resp.parsed

        if article is None:
            raise RuntimeError(f"Failed to draft AI tech video for {video.video_id}")

        cleaned_topics = [
            KeyTopic(timestamp=normalize_timestamp(t.timestamp), topic=t.topic.strip().lstrip("•-* ").strip())
            for t in article.key_topics
            if t.topic and t.topic.strip()
        ]
        cleaned_keywords = [k.strip().lstrip("#").strip() for k in article.keywords if k and k.strip()][:4]

        return AITechVideoArticle(
            video_id=video.video_id,
            platform="x" if is_x else "youtube",
            channel_name=video.channel_name,
            original_title=video.title,
            url=video.url,
            thumbnail="" if is_x else f"https://i.ytimg.com/vi/{video.video_id}/hqdefault.jpg",
            published_at=video.published_at,
            duration_seconds=video.duration_seconds,
            view_count=video.view_count,
            like_count=video.like_count,
            discovery_source=video.discovery_source,
            authority_type="x_official" if is_x else video.authority_type,
            authority_match=video.authority_match,
            speaker_or_institution=sel.speaker_or_institution.strip() or video.channel_name,
            authority_tier="A",
            impact_score=sel.impact_score,
            editor_score=sel.impact_score,
            selection_reason=sel.selection_reason.strip(),
            editor_note="",
            headline=article.headline.strip(),
            subheadline=article.subheadline.strip(),
            executive_summary=article.executive_summary.strip(),
            key_topics=cleaned_topics,
            keywords=cleaned_keywords,
            key_takeaway=article.key_takeaway.strip(),
        )

    # --- Desk 2: AI Technical Paper Reporter Agent ---
    def _select_papers(self, candidates: list[DiscoveredPaper]) -> PaperSelectionLLM:
        if not candidates:
            return PaperSelectionLLM(
                paper_desk_brief="이번 주 수집된 AI 기술 논문 후보가 없습니다.",
                selected_papers=[],
            )
        lines: list[str] = []
        for idx, p in enumerate(candidates, start=1):
            pub_str = p.published_at.astimezone(KST).strftime("%Y-%m-%d")
            aff = f" | 소속={p.affiliation}" if p.affiliation else ""
            upv = f" | 추천={p.upvotes}" if p.upvotes else ""
            lines.append(
                f"{idx}. arxiv_id={p.arxiv_id} | 출처={p.source}{aff}{upv} | 발행={pub_str}\n"
                f"   제목: {p.title}\n"
                f"   초록: {p.abstract[:320]}"
            )
        target_n = min(self.config.paper_desk.target_picks, len(candidates))
        topics_str = ", ".join(self.config.paper_desk.priority_topics)
        prompt = (
            f"당신은 [{self.config.paper_desk.agent_name}]입니다.\n"
            f"아래 최근 수집된 AI 논문 후보 {len(candidates)}편 중, 편집장에게 제출할 "
            f"기술적 독창성과 파급력이 가장 높은 논문 최대 {target_n}편을 선별하세요.\n\n"
            f"[우선 관심 주제]\n{topics_str}\n\n"
            f"- 반드시 아래 목록에 있는 정확한 arxiv_id만 선택하세요.\n"
            f"- 분야가 편중되지 않도록 LLM 추론, AI 에이전트, 멀티모달, 학습/효율화, 안전성, 코드, 로보틱스 등을 균형 있게 선정하세요.\n\n"
            f"--- 논문 후보 목록 ---\n" + "\n".join(lines)
        )
        resp = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=routine_generate_config(
                response_mime_type="application/json",
                response_schema=PaperSelectionLLM,
                temperature=0.2,
            ),
        )
        record_token_usage(
            project="Youtube-Curation-weekly",
            stage="ai_tech_paper_select",
            model=self.model,
            response=resp,
            input_mode="text",
        )
        if resp.parsed is None:
            raise ValueError("Empty paper selection response from Gemini.")
        return resp.parsed

    def _summarize_paper(self, paper: DiscoveredPaper, impact_score: int) -> CuratedPaper:
        max_chars = self.config.paper_desk.max_summary_chars
        authors_str = ", ".join(paper.authors[:5]) + (" et al." if len(paper.authors) > 5 else "")
        prompt = (
            f"당신은 [{self.config.paper_desk.agent_name}]입니다.\n"
            f"아래 AI 기술 논문의 제목과 초록을 바탕으로 한국어 심층 브리프를 작성하세요.\n\n"
            f"- arXiv ID: {paper.arxiv_id}\n"
            f"- 원문 제목: {paper.title}\n"
            f"- 저자: {authors_str}\n"
            f"- 소속 기관(추정): {paper.affiliation or '초록에서 확인 가능 시 기재'}\n"
            f"- 초록(Abstract):\n{paper.abstract}\n\n"
            f"[작성 규칙]\n"
            f"1. summary_ko는 반드시 한국어 공백 포함 600자~920자 분량으로 작성하며, 절대 {max_chars}자를 초과하지 마세요.\n"
            f"2. keywords는 사용자가 클릭해 필터링할 수 있도록 3~5개의 일관된 핵심 기술 키워드를 선정하세요.\n"
            f"3. 초록에 없는 수치나 사실을 지어내지 마세요.\n"
        )
        resp = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=routine_generate_config(
                response_mime_type="application/json",
                response_schema=PaperSummaryLLM,
                temperature=0.2,
            ),
        )
        record_token_usage(
            project="Youtube-Curation-weekly",
            stage="ai_tech_paper_summary",
            model=self.model,
            response=resp,
            input_mode="text",
        )
        parsed: Optional[PaperSummaryLLM] = resp.parsed
        if parsed is None:
            raise RuntimeError(f"Failed to summarize paper {paper.arxiv_id}")

        return CuratedPaper(
            arxiv_id=paper.arxiv_id,
            title_ko=parsed.title_ko.strip(),
            title_en=paper.title,
            authors_short=authors_str or "Unknown Authors",
            affiliation=paper.affiliation or parsed.affiliation.strip(),
            category=parsed.category,
            published_at=paper.published_at,
            arxiv_url=paper.arxiv_url,
            pdf_url=paper.pdf_url,
            project_url=paper.project_url,
            github_url=paper.github_url,
            upvotes=paper.upvotes,
            github_stars=paper.github_stars,
            source=paper.source,
            impact_score=impact_score,
            editor_score=impact_score,
            one_line_takeaway=parsed.one_line_takeaway.strip(),
            summary_ko=_enforce_max_chars(parsed.summary_ko, limit=max_chars),
            key_contributions=[c.strip().lstrip("•-* ").strip() for c in parsed.key_contributions if c and c.strip()][:3],
            keywords=[k.strip().lstrip("#").strip() for k in parsed.keywords if k and k.strip()][:5],
        )

    # --- Chief Editor Agent: AI Tech Editor-in-Chief ---
    def _convene_editor_in_chief(
        self,
        submitted_videos: list[AITechVideoArticle],
        submitted_papers: list[CuratedPaper],
        video_desk_brief: str,
        paper_desk_brief: str,
    ) -> AITechEditorReviewLLM:
        ed_cfg = self.config.editor_agent
        v_lines = []
        for idx, v in enumerate(submitted_videos, start=1):
            v_lines.append(
                f"{idx}. video_id={v.video_id} | 플랫폼={v.platform.upper()} | 연사/기관={v.speaker_or_institution} "
                f"| 채널={v.channel_name} | 기자점수={v.impact_score}\n"
                f"   헤드라인: {v.headline}\n"
                f"   요약: {v.executive_summary[:220]}"
            )
        p_lines = []
        for idx, p in enumerate(submitted_papers, start=1):
            p_lines.append(
                f"{idx}. arxiv_id={p.arxiv_id} | 분야={p.category} | 소속={p.affiliation or '-'} | 기자점수={p.impact_score}\n"
                f"   제목: {p.title_ko}\n"
                f"   핵심의의: {p.one_line_takeaway}"
            )

        prompt = (
            f"{ed_cfg.persona}\n\n"
            f"당신은 [{ed_cfg.name}]입니다.\n"
            f"두 개 전문 데스크 에이전트가 제출한 영상 초안 {len(submitted_videos)}편과 논문 초안 {len(submitted_papers)}편을 "
            f"모두 심사하여 최종 채택·탈락 여부, 기술 중요도 점수(editor_score), 편집장 한줄평(editor_note)을 결정하세요.\n\n"
            f"[지면 정원]\n"
            f"- AI 기술 영상: 최대 {ed_cfg.max_videos}편 승인 (가장 중요한 1편=1면 톱기사, 다음 {ed_cfg.front_highlight_count}편=1면 주요기사)\n"
            f"- AI 기술 논문: 최대 {ed_cfg.max_papers}편 승인 (가장 중요한 상위 {ed_cfg.featured_paper_count}편=편집장 핵심 논문)\n"
            f"- 비기술·규제·종말론·정치·단순 비즈니스 홍보 영상은 반드시 decision='drop', drop_category='non_technical'로 탈락시키세요.\n"
            f"- 제출된 모든 video_id와 arxiv_id에 대해 빠짐없이 결정을 내리고, 중요도가 높은 순서대로 정렬하세요.\n\n"
            f"=== [데스크 1] AI 기술 영상 초안 (동향: {video_desk_brief}) ===\n"
            + ("\n".join(v_lines) if v_lines else "(제출된 영상 없음)")
            + f"\n\n=== [데스크 2] AI 기술 논문 초안 (동향: {paper_desk_brief}) ===\n"
            + ("\n".join(p_lines) if p_lines else "(제출된 논문 없음)")
        )

        # Editor-in-Chief stays on higher-tier editor_model with full thinking enabled
        resp = self.client.models.generate_content(
            model=self.editor_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=AITechEditorReviewLLM,
                temperature=0.2,
            ),
        )
        record_token_usage(
            project="Youtube-Curation-weekly",
            stage="ai_tech_editor_in_chief",
            model=self.editor_model,
            response=resp,
            input_mode="text",
        )
        if resp.parsed is None:
            raise ValueError("Empty Editor-in-Chief review response from Gemini.")
        return resp.parsed

    def run(
        self,
        days: int = 7,
        published_after: Optional[datetime] = None,
        video_cache: Optional[VideoDraftCache] = None,
        paper_cache: Optional[PaperSummaryCache] = None,
        refresh: bool = False,
        max_workers: int = 4,
    ) -> AITechBriefEdition:
        cutoff = (
            published_after.astimezone(timezone.utc)
            if published_after is not None
            else datetime.now(timezone.utc) - timedelta(days=max(1, days))
        )

        # === Phase 1A: AI Technical Video Desk Agent ===
        section_proxy = self._build_section_proxy()
        yt_candidates = self.yt_discovery.discover_for_section(section_proxy, days=days, published_after=cutoff)
        x_handles = [(xh.handle, xh.label) for xh in self.config.video_desk.x_handles]
        x_candidates = self.x_discovery.discover(x_handles, published_after=cutoff)
        all_video_candidates = yt_candidates + x_candidates

        video_selection = self._select_videos(all_video_candidates)
        candidate_map = {v.video_id: v for v in all_video_candidates}

        chosen_videos: list[tuple[DiscoveredVideo, SelectedVideoLLM]] = []
        seen_vids: set[str] = set()
        for sel in video_selection.selected_videos:
            vid = sel.video_id.strip()
            if vid in candidate_map and vid not in seen_vids:
                seen_vids.add(vid)
                chosen_videos.append((candidate_map[vid], sel))
            if len(chosen_videos) >= self.config.video_desk.target_picks:
                break

        video_drafts_by_id: dict[str, AITechVideoArticle] = {}
        to_draft_videos: list[tuple[DiscoveredVideo, SelectedVideoLLM]] = []
        for v, sel in chosen_videos:
            if video_cache is not None and not refresh:
                cached = video_cache.get(v.video_id)
                if cached is not None:
                    video_drafts_by_id[v.video_id] = cached.model_copy(
                        update={
                            "view_count": v.view_count,
                            "like_count": v.like_count,
                            "speaker_or_institution": sel.speaker_or_institution.strip() or cached.speaker_or_institution,
                            "impact_score": sel.impact_score,
                            "selection_reason": sel.selection_reason.strip() or cached.selection_reason,
                        }
                    )
                    continue
            to_draft_videos.append((v, sel))

        if to_draft_videos:
            with ThreadPoolExecutor(max_workers=max(1, max_workers)) as ex:
                fmap = {ex.submit(self._draft_video_article, v, sel): v for v, sel in to_draft_videos}
                for fut in as_completed(fmap):
                    v = fmap[fut]
                    try:
                        art = fut.result()
                        video_drafts_by_id[v.video_id] = art
                        if video_cache is not None:
                            video_cache.put(art)
                            video_cache.save()
                    except Exception as exc:
                        logger.error("[AI Tech Video Desk] Failed to draft %s: %s", v.video_id, exc)

        submitted_videos = [video_drafts_by_id[v.video_id] for v, _ in chosen_videos if v.video_id in video_drafts_by_id]

        # === Phase 1B: AI Technical Paper Desk Agent ===
        paper_candidates = self.paper_discovery.discover(
            categories=self.config.paper_desk.arxiv_categories,
            published_after=cutoff,
            hf_max_results=self.config.paper_desk.hf_max_results,
            arxiv_max_results=self.config.paper_desk.arxiv_max_results,
        )
        paper_selection = self._select_papers(paper_candidates)
        paper_map = {p.arxiv_id: p for p in paper_candidates}

        chosen_papers: list[tuple[DiscoveredPaper, int]] = []
        seen_pids: set[str] = set()
        for sel_p in paper_selection.selected_papers:
            pid = PaperDiscoveryEngine._normalize_arxiv_id(sel_p.arxiv_id)
            if pid in paper_map and pid not in seen_pids:
                seen_pids.add(pid)
                chosen_papers.append((paper_map[pid], sel_p.impact_score))
            if len(chosen_papers) >= self.config.paper_desk.target_picks:
                break

        paper_drafts_by_id: dict[str, CuratedPaper] = {}
        to_sum_papers: list[tuple[DiscoveredPaper, int]] = []
        for p, score in chosen_papers:
            if paper_cache is not None and not refresh:
                cached_p = paper_cache.get(p.arxiv_id)
                if cached_p is not None:
                    paper_drafts_by_id[p.arxiv_id] = cached_p.model_copy(
                        update={"upvotes": max(p.upvotes, cached_p.upvotes), "impact_score": score}
                    )
                    continue
            to_sum_papers.append((p, score))

        if to_sum_papers:
            with ThreadPoolExecutor(max_workers=max(1, max_workers)) as ex:
                fmap = {ex.submit(self._summarize_paper, p, score): p for p, score in to_sum_papers}
                for fut in as_completed(fmap):
                    p = fmap[fut]
                    try:
                        cp = fut.result()
                        paper_drafts_by_id[p.arxiv_id] = cp
                        if paper_cache is not None:
                            paper_cache.put(cp)
                            paper_cache.save()
                    except Exception as exc:
                        logger.error("[AI Tech Paper Desk] Failed to summarize %s: %s", p.arxiv_id, exc)

        submitted_papers = [paper_drafts_by_id[p.arxiv_id] for p, _ in chosen_papers if p.arxiv_id in paper_drafts_by_id]

        # === Phase 2: AI Tech Editor-in-Chief Final Evaluation & Placement ===
        logger.info(
            "=== [%s] 최종 편집회의 시작 (영상 초안 %d편 + 논문 초안 %d편) ===",
            self.config.editor_agent.name,
            len(submitted_videos),
            len(submitted_papers),
        )
        review = self._convene_editor_in_chief(
            submitted_videos=submitted_videos,
            submitted_papers=submitted_papers,
            video_desk_brief=video_selection.video_desk_brief,
            paper_desk_brief=paper_selection.paper_desk_brief,
        )

        v_draft_map = {v.video_id: v for v in submitted_videos}
        p_draft_map = {p.arxiv_id: p for p in submitted_papers}
        dropped_items: list[DroppedTechItem] = []

        # Process Editor's video decisions
        approved_videos: list[AITechVideoArticle] = []
        handled_vids: set[str] = set()
        for dec in review.video_decisions:
            vid = dec.video_id.strip()
            if vid not in v_draft_map or vid in handled_vids:
                continue
            handled_vids.add(vid)
            draft = v_draft_map[vid]
            if dec.decision == "drop" or len(approved_videos) >= self.config.editor_agent.max_videos:
                dropped_items.append(
                    DroppedTechItem(
                        item_id=vid,
                        item_type="video",
                        title=draft.headline,
                        source_name=draft.channel_name,
                        drop_category="quota" if dec.decision == "approve" else dec.drop_category,
                        reason=dec.editor_note.strip() or "편집장 지면 정원/중요도 조정",
                    )
                )
                continue
            approved_videos.append(
                draft.model_copy(
                    update={
                        "speaker_or_institution": dec.speaker_or_institution.strip() or draft.speaker_or_institution,
                        "authority_tier": dec.authority_tier,
                        "editor_score": dec.editor_score,
                        "editor_note": dec.editor_note.strip(),
                    }
                )
            )
        # Fallback if editor omitted any video
        for draft in submitted_videos:
            if draft.video_id not in handled_vids and len(approved_videos) < self.config.editor_agent.max_videos:
                approved_videos.append(draft)

        approved_videos.sort(key=lambda x: (x.editor_score, x.impact_score), reverse=True)
        final_videos: list[AITechVideoArticle] = []
        for idx, v in enumerate(approved_videos, start=1):
            if idx == 1:
                pl = "lead"
            elif idx <= 1 + self.config.editor_agent.front_highlight_count:
                pl = "front_highlight"
            else:
                pl = "section"
            final_videos.append(v.model_copy(update={"rank": idx, "placement": pl}))

        # Process Editor's paper decisions
        approved_papers: list[CuratedPaper] = []
        handled_pids: set[str] = set()
        for dec in review.paper_decisions:
            pid = PaperDiscoveryEngine._normalize_arxiv_id(dec.arxiv_id)
            if pid not in p_draft_map or pid in handled_pids:
                continue
            handled_pids.add(pid)
            draft = p_draft_map[pid]
            if dec.decision == "drop" or len(approved_papers) >= self.config.editor_agent.max_papers:
                dropped_items.append(
                    DroppedTechItem(
                        item_id=pid,
                        item_type="paper",
                        title=draft.title_ko,
                        source_name=draft.affiliation or f"arXiv:{pid}",
                        drop_category="quota" if dec.decision == "approve" else dec.drop_category,
                        reason=dec.editor_note.strip() or "편집장 지면 정원/중요도 조정",
                    )
                )
                continue
            approved_papers.append(
                draft.model_copy(
                    update={
                        "editor_score": dec.editor_score,
                        "editor_note": dec.editor_note.strip(),
                    }
                )
            )
        for draft in submitted_papers:
            if draft.arxiv_id not in handled_pids and len(approved_papers) < self.config.editor_agent.max_papers:
                approved_papers.append(draft)

        approved_papers.sort(key=lambda x: (x.editor_score, x.impact_score, x.upvotes), reverse=True)
        final_papers: list[CuratedPaper] = []
        for idx, p in enumerate(approved_papers, start=1):
            pl = "featured" if idx <= self.config.editor_agent.featured_paper_count else "standard"
            final_papers.append(p.model_copy(update={"rank": idx, "placement": pl}))

        desk_reports = [
            DeskFunnelReport(
                desk_id="ai_tech_videos",
                desk_name="AI 기술 영상",
                agent_name=self.config.video_desk.agent_name,
                candidates_discovered=len(all_video_candidates),
                candidates_submitted=len(submitted_videos),
                final_approved=len(final_videos),
                desk_brief=video_selection.video_desk_brief.strip(),
            ),
            DeskFunnelReport(
                desk_id="ai_tech_papers",
                desk_name="AI 기술 논문",
                agent_name=self.config.paper_desk.agent_name,
                candidates_discovered=len(paper_candidates),
                candidates_submitted=len(submitted_papers),
                final_approved=len(final_papers),
                desk_brief=paper_selection.paper_desk_brief.strip(),
            ),
        ]

        return AITechBriefEdition(
            publication_title=self.config.publication_title,
            publication_subtitle=self.config.publication_subtitle,
            days=days,
            edition_headline=review.edition_headline.strip(),
            editors_note=review.editors_note.strip(),
            coordination_summary=review.coordination_summary.strip(),
            video_desk_brief=video_selection.video_desk_brief.strip(),
            paper_desk_brief=paper_selection.paper_desk_brief.strip(),
            cross_themes=[t.strip().lstrip("#") for t in review.cross_themes if t and t.strip()][:6],
            videos_discovered=len(yt_candidates),
            x_videos_discovered=len(x_candidates),
            papers_discovered=len(paper_candidates),
            lead_video=final_videos[0] if final_videos else None,
            front_highlights=final_videos[1 : 1 + self.config.editor_agent.front_highlight_count],
            videos=final_videos,
            papers=final_papers,
            desk_reports=desk_reports,
            dropped_items=dropped_items,
        )
