"""Gemini-powered newspaper article summarizer with local JSON caching."""

from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from core.gemini_cost_config import build_youtube_video_part, routine_generate_config
from core.gemini_summarizer import _fetch_transcript_text
from core.token_tracker import record_token_usage
from core.models import AgentConfig, KeyTopic, VideoItem

logger = logging.getLogger(__name__)


class NewspaperArticleLLM(BaseModel):
    """Structured editorial output requested from Gemini for a single video."""

    headline: str = Field(
        description=(
            "Financial Times 스타일의 신문기사 헤드라인 (한국어, 18~36자 내외). "
            "핵심 논지나 경제·지정학적 함의가 드러나는 임팩트 있는 제목."
        )
    )
    subheadline: str = Field(
        description="헤드라인 아래에 들어가는 부제(데크, 한국어 1문장, 40~75자 내외)."
    )
    executive_summary: str = Field(
        description=(
            "신문 기사 리드문 스타일의 핵심 요약 (한국어 2~3문장, 140~240자 내외). "
            "영상의 핵심 주장, 근거, 시사점을 명확하고 밀도 있게 서술."
        )
    )
    key_topics: list[KeyTopic] = Field(
        description=(
            "영상의 주요 논점 3~5개. 각 항목은 해당 내용이 시작되는 타임스탬프 "
            "('MM:SS' 또는 'HH:MM:SS')와 간결한 한국어 요약을 포함."
        )
    )
    keywords: list[str] = Field(
        description=(
            "기사 분류용 핵심 키워드 2~4개 (한국어 짧은 태그, 예: '관세·통상', '미중갈등', "
            "'금리·채권', '미국경제', 'AI·반도체', '중국경제', '공급망', '우-러 전쟁', "
            "'이란·중동', '한미동맹', '대만해협', '주식·자산배분', '유럽안보', '산업정책'). "
            "가능하면 표준화된 일관된 키워드를 사용하여 여러 기사 간 묶음이 잘 되도록 작성."
        )
    )
    category: str = Field(
        description=(
            "기사 대분류 섹션 중 가장 적합한 1개 선택: "
            "'거시경제·금융시장', '국제통상·관세', '미중·인도태평양', "
            "'유럽·우-러 안보', '중동·이란', 'AI·테크·산업'"
        )
    )


class NewspaperArticleRecord(BaseModel):
    """Full cached record combining VideoItem metadata and NewspaperArticleLLM content."""

    video_id: str
    agent_id: str
    agent_name: str
    institution: str
    original_title: str
    url: str
    published_at: datetime
    headline: str
    subheadline: str
    executive_summary: str
    key_topics: list[KeyTopic]
    keywords: list[str]
    category: str
    summarized_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def timestamp_to_seconds(ts: str) -> int:
    """Convert 'MM:SS' or 'HH:MM:SS' to total integer seconds."""
    cleaned = ts.strip().strip("[]").strip()
    # If a range like '02:15~04:00' or '02:15-04:00' was returned, take the start
    cleaned = re.split(r"[~\-]", cleaned)[0].strip()
    match = re.search(r"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})", cleaned)
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def normalize_timestamp(ts: str) -> str:
    """Return a clean 'MM:SS' or 'HH:MM:SS' label."""
    sec = timestamp_to_seconds(ts)
    hours, rem = divmod(sec, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


class ArticleCache:
    """Simple JSON file cache for NewspaperArticleRecord keyed by video_id."""

    def __init__(self, path: str | Path = "data/weekly_newspaper_cache.json") -> None:
        self.path = Path(path)
        self._records: dict[str, NewspaperArticleRecord] = {}

    def load(self) -> None:
        if not self.path.exists():
            self._records = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._records = {
                vid: NewspaperArticleRecord.model_validate(item)
                for vid, item in raw.items()
            }
        except Exception as exc:
            logger.warning("Failed to load article cache (%s); starting empty.", exc)
            self._records = {}

    def get(self, video_id: str) -> Optional[NewspaperArticleRecord]:
        return self._records.get(video_id)

    def put(self, record: NewspaperArticleRecord) -> None:
        self._records[record.video_id] = record

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            vid: rec.model_dump(mode="json")
            for vid, rec in self._records.items()
        }
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


class NewspaperSummarizer:
    """Generates Financial Times-style Korean newspaper articles from YouTube videos."""

    STANDARD_KEYWORDS = [
        "관세·통상",
        "미중갈등",
        "금리·채권",
        "미국경제",
        "주식·자산배분",
        "AI·반도체",
        "중국경제",
        "공급망",
        "우-러 전쟁",
        "이란·중동",
        "북한·한반도",
        "대만·안보",
        "산업정책",
        "유럽·대서양",
    ]

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash") -> None:
        clean_key = (api_key or "").strip()
        if not clean_key or clean_key == "your_gemini_api_key_here":
            raise ValueError("Valid GEMINI_API_KEY is required.")
        self.client = genai.Client(api_key=clean_key)
        self.model = model

    def _build_prompt(self, video: VideoItem, agent: AgentConfig) -> str:
        kw_guide = ", ".join(self.STANDARD_KEYWORDS)
        return (
            f"{agent.summary.persona}\n\n"
            f"당신은 Financial Times(FT) 스타일의 주간 경제·지정학 신문 편집장이기도 합니다.\n"
            f"아래 유튜브 영상을 분석하여 한국어 신문 기사 형태로 작성해 주세요.\n"
            f"- 기관(채널명): {video.channel_name}\n"
            f"- 원본 영상 제목: {video.title}\n"
            f"- 영상 URL: {video.url}\n\n"
            f"[작성 규칙]\n"
            f"1. headline: 신문 1면/섹션 기사처럼 핵심 논지가 한눈에 들어오는 한국어 헤드라인 (18~36자, 따옴표 남발 금지).\n"
            f"2. subheadline: 헤드라인을 보완하는 1문장 부제 (40~75자).\n"
            f"3. executive_summary: 독자가 영상을 보지 않고도 핵심 맥락·근거·시사점을 파악할 수 있는 2~3문장 요약 (140~240자).\n"
            f"4. key_topics: 영상의 핵심 주제 3~5개. 각 항목마다 해당 내용이 시작되는 정확한 타임스탬프('MM:SS' 또는 'HH:MM:SS')와 간결한 1줄 요약을 작성.\n"
            f"5. keywords: 기사 분류용 키워드 2~4개. 다음 표준 키워드 풀을 우선 활용하고 필요시 1개 이내로 구체적 키워드 추가: [{kw_guide}]\n"
            f"6. category: '거시경제·금융시장', '국제통상·관세', '미중·인도태평양', '유럽·우-러 안보', '중동·이란', 'AI·테크·산업' 중 정확히 1개 선택.\n"
        )

    def _summarize_via_transcript(
        self, video: VideoItem, agent: AgentConfig, transcript_text: str
    ) -> NewspaperArticleLLM:
        prompt = (
            f"{self._build_prompt(video, agent)}\n"
            f"--- 영상 자막 (타임스탬프 포함) ---\n{transcript_text}"
        )
        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=routine_generate_config(
                response_mime_type="application/json",
                response_schema=NewspaperArticleLLM,
                temperature=0.25,
            ),
        )
        record_token_usage(
            project="Youtube-Curation-weekly",
            stage="weekly_newspaper_transcript",
            model=self.model,
            response=response,
            input_mode="transcript",
        )
        if response.parsed is None:
            raise ValueError("Empty structured response from Gemini (transcript).")
        return response.parsed

    def _summarize_via_video_url(
        self, video: VideoItem, agent: AgentConfig
    ) -> NewspaperArticleLLM:
        prompt = self._build_prompt(video, agent)
        response = self.client.models.generate_content(
            model=self.model,
            contents=[
                build_youtube_video_part(video.url),
                prompt,
            ],
            config=routine_generate_config(
                response_mime_type="application/json",
                response_schema=NewspaperArticleLLM,
                temperature=0.25,
                low_media_resolution=True,
            ),
        )
        record_token_usage(
            project="Youtube-Curation-weekly",
            stage="weekly_newspaper_video_url",
            model=self.model,
            response=response,
            input_mode="video_url",
        )
        if response.parsed is None:
            raise ValueError("Empty structured response from Gemini (video URL).")
        return response.parsed

    def summarize_video(
        self, video: VideoItem, agent: AgentConfig
    ) -> NewspaperArticleRecord:
        article: Optional[NewspaperArticleLLM] = None
        transcript = _fetch_transcript_text(video.video_id)

        if transcript:
            try:
                logger.info(
                    "Summarizing [%s] %s via transcript (%d chars)",
                    video.channel_name,
                    video.video_id,
                    len(transcript),
                )
                article = self._summarize_via_transcript(video, agent, transcript)
            except Exception as exc:
                logger.warning(
                    "Transcript summarization failed for %s (%s); trying video URL.",
                    video.video_id,
                    exc,
                )

        if article is None:
            try:
                logger.info(
                    "Summarizing [%s] %s via YouTube URL input",
                    video.channel_name,
                    video.video_id,
                )
                article = self._summarize_via_video_url(video, agent)
            except Exception as exc:
                if video.description:
                    logger.warning(
                        "YouTube URL failed for %s (%s); falling back to description.",
                        video.video_id,
                        exc,
                    )
                    article = self._summarize_via_transcript(
                        video,
                        agent,
                        f"[영상 설명 기반 요약 - 자막 미제공]\n{video.description}",
                    )
                else:
                    raise RuntimeError(
                        f"Unable to summarize {video.video_id}: {exc}"
                    ) from exc

        cleaned_topics: list[KeyTopic] = []
        for t in article.key_topics:
            topic_text = t.topic.strip().lstrip("•-* ").strip()
            if not topic_text:
                continue
            cleaned_topics.append(
                KeyTopic(
                    timestamp=normalize_timestamp(t.timestamp),
                    topic=topic_text,
                )
            )

        cleaned_keywords = [
            kw.strip().lstrip("#").strip()
            for kw in article.keywords
            if kw and kw.strip()
        ][:4]

        return NewspaperArticleRecord(
            video_id=video.video_id,
            agent_id=agent.id,
            agent_name=agent.name,
            institution=video.channel_name,
            original_title=video.title,
            url=video.url,
            published_at=video.published_at,
            headline=article.headline.strip(),
            subheadline=article.subheadline.strip(),
            executive_summary=article.executive_summary.strip(),
            key_topics=cleaned_topics,
            keywords=cleaned_keywords,
            category=article.category.strip(),
        )

    def summarize_batch(
        self,
        items: list[tuple[VideoItem, AgentConfig]],
        cache: ArticleCache,
        refresh: bool = False,
        max_workers: int = 4,
    ) -> list[NewspaperArticleRecord]:
        """Summarize a list of (VideoItem, AgentConfig) with caching and concurrency."""
        results: dict[str, NewspaperArticleRecord] = {}
        to_process: list[tuple[VideoItem, AgentConfig]] = []

        for video, agent in items:
            if not refresh:
                cached = cache.get(video.video_id)
                if cached is not None:
                    results[video.video_id] = cached
                    continue
            to_process.append((video, agent))

        logger.info(
            "Batch summary: %d cached, %d to summarize via Gemini.",
            len(results),
            len(to_process),
        )

        if to_process:
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_map = {
                    executor.submit(self.summarize_video, video, agent): video
                    for video, agent in to_process
                }
                for future in as_completed(future_map):
                    video = future_map[future]
                    try:
                        rec = future.result()
                        results[video.video_id] = rec
                        cache.put(rec)
                        cache.save()
                    except Exception as exc:
                        logger.error(
                            "Failed to summarize [%s] %s (%s): %s",
                            video.channel_name,
                            video.title,
                            video.video_id,
                            exc,
                        )

        # Preserve newest-first order
        ordered = [
            results[v.video_id] for v, _ in items if v.video_id in results
        ]
        ordered.sort(key=lambda r: r.published_at, reverse=True)
        return ordered
