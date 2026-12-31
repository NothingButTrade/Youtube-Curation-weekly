"""Autonomous Section Reporter Agent: discovers, selects, and drafts FT-style articles."""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from core.editorial_models import (
    DiscoveredVideo,
    SectionAgentConfig,
    SectionArticleDraft,
    SectionDeskReport,
)
from core.gemini_cost_config import build_youtube_video_part, routine_generate_config
from core.gemini_summarizer import _fetch_transcript_text
from core.models import KeyTopic
from core.newspaper_summarizer import normalize_timestamp
from core.youtube_discovery import YouTubeDiscoveryEngine
from core.token_tracker import record_token_usage

logger = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))


class SelectedCandidateLLM(BaseModel):
    """A single video selected by a section reporter agent."""

    video_id: str = Field(description="선별된 영상의 정확한 video_id")
    impact_score: int = Field(
        ge=1,
        le=100,
        description="영상의 영향력·심도·시의성 종합 점수 (1~100, 80 이상은 매우 우수)",
    )
    selection_reason: str = Field(
        description="이 영상을 해당 섹션 기사로 선별한 핵심 이유 (한국어 1문장, 35~80자)"
    )


class SectionSelectionLLM(BaseModel):
    """Structured curation decision from a section reporter agent."""

    desk_brief: str = Field(
        description=(
            "이번 주 해당 섹션에서 수집된 영상들을 종합한 데스크 동향 요약 "
            "(한국어 2문장, 90~180자)."
        )
    )
    selected_videos: list[SelectedCandidateLLM] = Field(
        description="선별된 핵심 영상 목록 (영향력 높은 순으로 정렬)"
    )


class SectionArticleLLM(BaseModel):
    """Structured FT-style article draft generated from a selected video."""

    headline: str = Field(
        description=(
            "Financial Times 스타일의 신문기사 헤드라인 (한국어, 18~36자 내외). "
            "핵심 논지와 산업·시장 함의가 드러나는 임팩트 있는 제목."
        )
    )
    subheadline: str = Field(
        description="헤드라인 아래에 들어가는 부제(데크, 한국어 1문장, 40~75자 내외)."
    )
    executive_summary: str = Field(
        description=(
            "신문 기사 리드문 스타일의 핵심 요약 (한국어 2~3문장, 150~250자 내외). "
            "영상의 핵심 주장, 구체적 근거/수치, 시사점을 밀도 있게 서술."
        )
    )
    key_topics: list[KeyTopic] = Field(
        description=(
            "영상의 주요 논점 3~5개. 각 항목은 해당 내용이 시작되는 타임스탬프 "
            "('MM:SS' 또는 'HH:MM:SS')와 간결한 한국어 요약을 포함."
        )
    )
    keywords: list[str] = Field(
        description="기사 분류용 핵심 키워드 2~4개 (짧은 한국어 태그)"
    )
    key_takeaway: str = Field(
        description="독자/투자자/의사결정자가 반드시 기억해야 할 핵심 시사점 1문장 (한국어, 40~85자)"
    )


class DraftCache:
    """Local JSON cache for SectionArticleDraft keyed by '{section_id}:{video_id}'."""

    def __init__(self, path: str | Path = "data/editorial_draft_cache.json") -> None:
        self.path = Path(path)
        self._records: dict[str, SectionArticleDraft] = {}

    def load(self) -> None:
        if not self.path.exists():
            self._records = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._records = {
                key: SectionArticleDraft.model_validate(item)
                for key, item in raw.items()
            }
        except Exception as exc:
            logger.warning("Failed to load editorial draft cache (%s); starting empty.", exc)
            self._records = {}

    def get(self, section_id: str, video_id: str) -> Optional[SectionArticleDraft]:
        return self._records.get(f"{section_id}:{video_id}")

    def put(self, draft: SectionArticleDraft) -> None:
        self._records[f"{draft.section_id}:{draft.video_id}"] = draft

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            key: rec.model_dump(mode="json")
            for key, rec in self._records.items()
        }
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def _format_duration_label(seconds: int) -> str:
    if seconds <= 0:
        return "00:00"
    hours, rem = divmod(seconds, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


class SectionReporterAgent:
    """Domain-specific reporter agent that discovers, curates, and drafts section articles."""

    def __init__(
        self,
        config: SectionAgentConfig,
        discovery: YouTubeDiscoveryEngine,
        gemini_api_key: str,
        model: str = "gemini-2.5-flash",
    ) -> None:
        clean_key = (gemini_api_key or "").strip()
        if not clean_key or clean_key == "your_gemini_api_key_here":
            raise ValueError("Valid GEMINI_API_KEY is required.")
        self.config = config
        self.discovery = discovery
        self.client = genai.Client(api_key=clean_key)
        self.model = model

    def _select_candidates(
        self,
        candidates: list[DiscoveredVideo],
    ) -> SectionSelectionLLM:
        """Evaluate candidate videos and pick the most impactful ones for this section."""
        if not candidates:
            return SectionSelectionLLM(
                desk_brief="이번 주 수집된 후보 영상이 없습니다.",
                selected_videos=[],
            )

        candidate_lines: list[str] = []
        for idx, v in enumerate(candidates, start=1):
            pub_str = v.published_at.astimezone(KST).strftime("%Y-%m-%d")
            dur_str = _format_duration_label(v.duration_seconds)
            desc_short = v.description.replace("\n", " ").strip()[:240]
            candidate_lines.append(
                f"{idx}. video_id={v.video_id} | 채널={v.channel_name} | "
                f"권위검증={v.authority_match} ({v.authority_type}) | "
                f"발행={pub_str} | 길이={dur_str}\n"
                f"   제목: {v.title}\n"
                f"   설명: {desc_short}"
            )

        target_n = min(self.config.target_picks, len(candidates))
        prompt = (
            f"{self.config.persona}\n\n"
            f"당신은 주간 신문의 [{self.config.section_name} ({self.config.section_name_en})] 섹션 담당 데스크 에이전트입니다.\n"
            f"아래 최근 1주일간 수집된 후보 유튜브 영상 {len(candidates)}개 중에서, "
            f"독자에게 가장 유의미하고 권위 있는 최정예 영상 최대 {target_n}개를 선별하세요.\n\n"
            f"[선별 기준]\n{self.config.selection_criteria}\n\n"
            f"[절대 원칙 — 듣보잡/2차 해설 채널 배제]\n"
            f"- 조회수나 구독자 수는 완전히 무시하세요. 오직 '권위 있는 연사/기관의 1차 직접 발언' 여부와 통찰의 깊이만 평가합니다.\n"
            f"- 유명 연사 이름이 제목에 있더라도, 정체불명의 개인 유튜버·클릭베이트 채널·남의 발언을 짜깁기/요약/리액션하는 2차 채널은 절대 선별하지 마세요.\n"
            f"- 반드시 아래 목록에 있는 정확한 video_id만 선택하세요.\n"
            f"- 동일 채널에 지나치게 편중되지 않도록(가능하면 채널당 최대 2개) 다양한 권위 기관·연사의 시각을 확보하세요.\n"
            f"- 권위와 통찰이 높은 순서대로 정렬하세요.\n\n"
            f"--- 후보 영상 목록 ---\n" + "\n".join(candidate_lines)
        )

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=routine_generate_config(
                response_mime_type="application/json",
                response_schema=SectionSelectionLLM,
                temperature=0.2,
            ),
        )
        if response.parsed is None:
            raise ValueError(f"[{self.config.id}] Empty selection response from Gemini.")
        record_token_usage(
            project="Youtube-Curation-weekly",
            stage=f"section_select_{self.config.id}",
            model=self.model,
            response=response,
            input_mode="text",
        )
        return response.parsed

    def _build_article_prompt(self, video: DiscoveredVideo) -> str:
        return (
            f"{self.config.persona}\n\n"
            f"당신은 Financial Times 스타일 주간 신문의 [{self.config.section_name}] 섹션 담당 기자입니다.\n"
            f"아래 선별된 유튜브 영상을 분석하여 밀도 높은 한국어 신문 기사 초안을 작성하세요.\n"
            f"- 담당 섹션: {self.config.section_name} ({self.config.section_name_en})\n"
            f"- 채널/기관명: {video.channel_name}\n"
            f"- 원본 영상 제목: {video.title}\n"
            f"- 조회수: {video.view_count:,}회 | 길이: {_format_duration_label(video.duration_seconds)}\n"
            f"- 영상 URL: {video.url}\n\n"
            f"[작성 규칙]\n"
            f"1. headline: 신문 섹션 기사처럼 핵심 논지가 한눈에 들어오는 한국어 헤드라인 (18~36자, 따옴표 남발 금지).\n"
            f"2. subheadline: 헤드라인을 보완하는 1문장 부제 (40~75자).\n"
            f"3. executive_summary: 독자가 영상을 보지 않고도 핵심 논지·수치·시사점을 파악할 수 있는 2~3문장 리드 요약 (150~250자).\n"
            f"4. key_topics: 영상의 핵심 논점 3~5개. 각 항목마다 해당 내용이 시작되는 정확한 타임스탬프('MM:SS' 또는 'HH:MM:SS')와 간결한 한국어 1줄 요약.\n"
            f"5. keywords: 기사 분류용 핵심 키워드 2~4개 (짧은 한국어 태그).\n"
            f"6. key_takeaway: 이 영상에서 독자가 반드시 챙겨야 할 핵심 인사이트 1문장 (40~85자).\n"
        )

    def _draft_article(
        self,
        video: DiscoveredVideo,
        impact_score: int,
        selection_reason: str,
    ) -> SectionArticleDraft:
        article: Optional[SectionArticleLLM] = None
        transcript = _fetch_transcript_text(video.video_id)

        if transcript:
            try:
                logger.info(
                    "[%s] Drafting [%s] %s via transcript (%d chars)",
                    self.config.id,
                    video.channel_name,
                    video.video_id,
                    len(transcript),
                )
                prompt = (
                    f"{self._build_article_prompt(video)}\n"
                    f"--- 영상 자막 (타임스탬프 포함) ---\n{transcript}"
                )
                resp = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=routine_generate_config(
                        response_mime_type="application/json",
                        response_schema=SectionArticleLLM,
                        temperature=0.25,
                    ),
                )
                record_token_usage(
                    project="Youtube-Curation-weekly",
                    stage=f"section_draft_{self.config.id}",
                    model=self.model,
                    response=resp,
                    input_mode="transcript",
                )
                article = resp.parsed
            except Exception as exc:
                logger.warning(
                    "[%s] Transcript draft failed for %s (%s); trying video URL.",
                    self.config.id,
                    video.video_id,
                    exc,
                )

        if article is None:
            try:
                logger.info(
                    "[%s] Drafting [%s] %s via YouTube URL",
                    self.config.id,
                    video.channel_name,
                    video.video_id,
                )
                resp = self.client.models.generate_content(
                    model=self.model,
                    contents=[
                        build_youtube_video_part(video.url),
                        self._build_article_prompt(video),
                    ],
                    config=routine_generate_config(
                        response_mime_type="application/json",
                        response_schema=SectionArticleLLM,
                        temperature=0.25,
                        low_media_resolution=True,
                    ),
                )
                record_token_usage(
                    project="Youtube-Curation-weekly",
                    stage=f"section_draft_{self.config.id}",
                    model=self.model,
                    response=resp,
                    input_mode="video_url",
                )
                article = resp.parsed
            except Exception as exc:
                logger.warning(
                    "[%s] Video URL draft failed for %s (%s); falling back to metadata.",
                    self.config.id,
                    video.video_id,
                    exc,
                )
                fallback_prompt = (
                    f"{self._build_article_prompt(video)}\n"
                    f"--- 영상 설명 기반 요약 (자막 미제공) ---\n"
                    f"제목: {video.title}\n설명: {video.description or '(설명 없음)'}"
                )
                resp = self.client.models.generate_content(
                    model=self.model,
                    contents=fallback_prompt,
                    config=routine_generate_config(
                        response_mime_type="application/json",
                        response_schema=SectionArticleLLM,
                        temperature=0.25,
                    ),
                )
                record_token_usage(
                    project="Youtube-Curation-weekly",
                    stage=f"section_draft_fallback_{self.config.id}",
                    model=self.model,
                    response=resp,
                    input_mode="text",
                )
                article = resp.parsed

        if article is None:
            raise RuntimeError(f"Failed to generate article draft for {video.video_id}")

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

        return SectionArticleDraft(
            video_id=video.video_id,
            section_id=self.config.id,
            section_name=self.config.section_name,
            section_name_en=self.config.section_name_en,
            accent_color=self.config.accent_color,
            agent_name=self.config.agent_name,
            channel_name=video.channel_name,
            original_title=video.title,
            url=video.url,
            published_at=video.published_at,
            duration_seconds=video.duration_seconds,
            view_count=video.view_count,
            like_count=video.like_count,
            comment_count=video.comment_count,
            discovery_source=video.discovery_source,
            authority_type=video.authority_type,
            authority_match=video.authority_match,
            impact_score=impact_score,
            selection_reason=selection_reason.strip(),
            headline=article.headline.strip(),
            subheadline=article.subheadline.strip(),
            executive_summary=article.executive_summary.strip(),
            key_topics=cleaned_topics,
            keywords=cleaned_keywords,
            key_takeaway=article.key_takeaway.strip(),
        )

    def run(
        self,
        days: int = 7,
        cache: Optional[DraftCache] = None,
        refresh: bool = False,
        max_workers: int = 3,
        published_after: Optional[datetime] = None,
    ) -> SectionDeskReport:
        """Execute full section workflow: discover -> select -> summarize -> desk report."""
        logger.info(
            "=== [%s] %s 시작 (최근 %d일%s) ===",
            self.config.id,
            self.config.agent_name,
            days,
            f", 기준: {published_after.astimezone(KST).strftime('%Y-%m-%d %H:%M KST')}~" if published_after else "",
        )
        candidates = self.discovery.discover_for_section(
            self.config,
            days=days,
            published_after=published_after,
        )
        if not candidates:
            return SectionDeskReport(
                section_id=self.config.id,
                section_name=self.config.section_name,
                section_name_en=self.config.section_name_en,
                accent_color=self.config.accent_color,
                agent_name=self.config.agent_name,
                candidates_discovered=0,
                candidates_selected=0,
                desk_brief="이번 주 수집된 유의미한 영상 후보가 없습니다.",
                drafts=[],
            )

        selection = self._select_candidates(candidates)
        candidate_map = {v.video_id: v for v in candidates}

        chosen: list[tuple[DiscoveredVideo, int, str]] = []
        seen_ids: set[str] = set()
        for pick in selection.selected_videos:
            vid = pick.video_id.strip()
            if vid in candidate_map and vid not in seen_ids:
                seen_ids.add(vid)
                chosen.append((candidate_map[vid], pick.impact_score, pick.selection_reason))
            if len(chosen) >= self.config.target_picks:
                break

        # Fallback if LLM returned fewer valid IDs than expected
        if not chosen:
            for v in candidates[: self.config.target_picks]:
                chosen.append((v, 75, "높은 조회수와 주제 적합성으로 자동 선별"))

        logger.info(
            "[%s] Agent selected %d/%d candidate(s). Drafting articles...",
            self.config.id,
            len(chosen),
            len(candidates),
        )

        drafts_by_id: dict[str, SectionArticleDraft] = {}
        to_draft: list[tuple[DiscoveredVideo, int, str]] = []

        for video, score, reason in chosen:
            if cache is not None and not refresh:
                cached = cache.get(self.config.id, video.video_id)
                if cached is not None:
                    # Update latest stats & selection metadata while preserving summary
                    updated = cached.model_copy(
                        update={
                            "view_count": video.view_count,
                            "like_count": video.like_count,
                            "comment_count": video.comment_count,
                            "authority_type": video.authority_type,
                            "authority_match": video.authority_match,
                            "impact_score": score,
                            "selection_reason": reason.strip() or cached.selection_reason,
                        }
                    )
                    drafts_by_id[video.video_id] = updated
                    continue
            to_draft.append((video, score, reason))

        if to_draft:
            with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
                future_map = {
                    executor.submit(self._draft_article, video, score, reason): video
                    for video, score, reason in to_draft
                }
                for future in as_completed(future_map):
                    video = future_map[future]
                    try:
                        draft = future.result()
                        drafts_by_id[video.video_id] = draft
                        if cache is not None:
                            cache.put(draft)
                            cache.save()
                    except Exception as exc:
                        logger.error(
                            "[%s] Failed to draft article for %s (%s): %s",
                            self.config.id,
                            video.title,
                            video.video_id,
                            exc,
                        )

        ordered_drafts = [
            drafts_by_id[v.video_id]
            for v, _, _ in chosen
            if v.video_id in drafts_by_id
        ]

        return SectionDeskReport(
            section_id=self.config.id,
            section_name=self.config.section_name,
            section_name_en=self.config.section_name_en,
            accent_color=self.config.accent_color,
            agent_name=self.config.agent_name,
            candidates_discovered=len(candidates),
            candidates_selected=len(ordered_drafts),
            desk_brief=selection.desk_brief.strip(),
            drafts=ordered_drafts,
        )
