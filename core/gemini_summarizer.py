"""Gemini-powered YouTube video summarizer with strict 500-char summary body enforcement."""

from __future__ import annotations

import logging
from typing import Optional

from google import genai
from google.genai import types

from core.gemini_cost_config import build_youtube_video_part, routine_generate_config
from core.models import SummaryConfig, VideoItem, VideoSummary
from core.token_tracker import record_token_usage

logger = logging.getLogger(__name__)


def format_summary_body(summary: VideoSummary) -> str:
    """Render structured VideoSummary into the Telegram summary body text (plain text <= 500 chars)."""
    lines: list[str] = [
        "💡 핵심 요약",
        summary.executive_summary.strip(),
        "",
        "📌 주요 주제",
    ]
    for item in summary.key_topics:
        ts = item.timestamp.strip().strip("[]").strip()
        topic = item.topic.strip().lstrip("•-* ").strip()
        if not topic:
            continue
        if ts:
            lines.append(f"• [{ts}] {topic}")
        else:
            lines.append(f"• {topic}")

    return "\n".join(lines).strip()


def _fetch_transcript_text(video_id: str, max_chars: int = 30000) -> Optional[str]:
    """Fallback: fetch timestamped YouTube transcript using youtube-transcript-api."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        api = YouTubeTranscriptApi()
        transcript = api.fetch(video_id, languages=["ko", "en", "en-US", "en-GB"])
        segments: list[str] = []
        total_len = 0
        for snippet in transcript:
            start_sec = int(getattr(snippet, "start", 0))
            mins, secs = divmod(start_sec, 60)
            text = str(getattr(snippet, "text", "")).replace("\n", " ").strip()
            if not text:
                continue
            line = f"[{mins:02d}:{secs:02d}] {text}"
            if total_len + len(line) > max_chars:
                break
            segments.append(line)
            total_len += len(line) + 1
        return "\n".join(segments) if segments else None
    except Exception as exc:
        logger.warning("Transcript fetch failed for %s: %s", video_id, exc)
        return None


class GeminiSummarizer:
    """Summarizes YouTube videos using Gemini API and enforces max_body_chars (default 500)."""

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash") -> None:
        clean_key = (api_key or "").strip()
        if not clean_key or clean_key == "your_gemini_api_key_here":
            raise ValueError("Valid GEMINI_API_KEY is required.")
        self.client = genai.Client(api_key=clean_key)
        self.model = model

    def _build_prompt(self, video: VideoItem, config: SummaryConfig) -> str:
        return (
            f"{config.persona}\n\n"
            f"아래 유튜브 영상을 분석하여 한국어(ko)로 요약해 주세요.\n"
            f"- 채널명: {video.channel_name}\n"
            f"- 영상 제목: {video.title}\n"
            f"- 영상 URL: {video.url}\n\n"
            f"[작성 규칙 - 매우 중요]\n"
            f"1. executive_summary: 영상의 핵심 결론과 주요 시사점을 1~2문장으로 압축.\n"
            f"2. key_topics: 주요 주제를 개조식으로 3~5개 작성하고, 각 주제가 시작되는 영상 내 위치(timestamp)를 반드시 'MM:SS' 또는 'HH:MM:SS' 형식으로 기입 (예: 02:15).\n"
            f"3. 추천 시청 구간 섹션은 작성하지 마세요.\n"
            f"4. 모든 항목을 합친 최종 본문 길이가 공백 포함 반드시 {config.max_body_chars}자 이내여야 합니다. "
            f"(목표: 380~460자 내외로 밀도 있게 작성)\n"
        )

    def _summarize_via_video_url(
        self,
        video: VideoItem,
        config: SummaryConfig,
    ) -> VideoSummary:
        prompt = self._build_prompt(video, config)
        response = self.client.models.generate_content(
            model=self.model,
            contents=[
                build_youtube_video_part(video.url),
                prompt,
            ],
            config=routine_generate_config(
                response_mime_type="application/json",
                response_schema=VideoSummary,
                temperature=0.2,
                low_media_resolution=True,
            ),
        )
        record_token_usage(
            project="Youtube-Curation-weekly",
            stage="gemini_summarizer_video_url",
            model=self.model,
            response=response,
            input_mode="video_url",
        )
        if response.parsed is None:
            raise ValueError("Gemini returned empty structured response for video URL.")
        return response.parsed

    def _summarize_via_transcript(
        self,
        video: VideoItem,
        config: SummaryConfig,
        transcript_text: str,
    ) -> VideoSummary:
        prompt = (
            f"{self._build_prompt(video, config)}\n"
            f"--- 영상 자막 (타임스탬프 포함) ---\n{transcript_text}"
        )
        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=routine_generate_config(
                response_mime_type="application/json",
                response_schema=VideoSummary,
                temperature=0.2,
            ),
        )
        record_token_usage(
            project="Youtube-Curation-weekly",
            stage="gemini_summarizer_transcript",
            model=self.model,
            response=response,
            input_mode="transcript",
        )
        if response.parsed is None:
            raise ValueError("Gemini returned empty structured response for transcript.")
        return response.parsed

    def _compress_body(self, body: str, max_chars: int) -> str:
        """Compress an over-length summary body to strictly fit within max_chars."""
        target = max(100, max_chars - 25)
        prompt = (
            f"아래 유튜브 요약 본문이 현재 {len(body)}자입니다.\n"
            f"이모지 제목(💡 핵심 요약 / 📌 주요 주제)과 개조식 형식, 각 주제의 '[MM:SS]' 타임스탬프, 핵심 메시지는 유지하되 "
            f"반드시 공백 포함 {target}자 이내(절대 {max_chars}자 초과 금지)로 압축해 주세요.\n"
            f"불필요한 설명 없이 압축된 본문 텍스트만 출력하세요.\n\n"
            f"{body}"
        )
        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=routine_generate_config(temperature=0.1),
        )
        record_token_usage(
            project="Youtube-Curation-weekly",
            stage="gemini_summarizer_compress",
            model=self.model,
            response=response,
            input_mode="text",
        )
        compressed = (response.text or "").strip()
        return compressed if compressed else body

    def summarize(self, video: VideoItem, config: SummaryConfig) -> str:
        """Generate a formatted summary body strictly within config.max_body_chars.

        Uses a transcript-first strategy for ~50x lower token cost and faster latency,
        falling back to direct Gemini YouTube URL multimodal analysis if transcript
        extraction is unavailable.
        """
        summary_obj: Optional[VideoSummary] = None
        transcript = _fetch_transcript_text(video.video_id)

        if transcript:
            try:
                logger.info(
                    "Summarizing via transcript-first mode (%d chars): %s",
                    len(transcript),
                    video.video_id,
                )
                summary_obj = self._summarize_via_transcript(video, config, transcript)
            except Exception as exc:
                logger.warning(
                    "Transcript summarization failed for %s (%s); falling back to YouTube URL input.",
                    video.video_id,
                    exc,
                )

        if summary_obj is None:
            try:
                logger.info(
                    "Transcript unavailable; falling back to Gemini YouTube URL input: %s",
                    video.video_id,
                )
                summary_obj = self._summarize_via_video_url(video, config)
            except Exception as exc:
                if video.description:
                    logger.warning(
                        "YouTube URL fallback failed for %s (%s); falling back to description.",
                        video.video_id,
                        exc,
                    )
                    summary_obj = self._summarize_via_transcript(
                        video,
                        config,
                        f"[영상 설명 기반 요약]\n{video.description}",
                    )
                else:
                    raise RuntimeError(
                        f"Unable to summarize video {video.video_id}: transcript, URL input, and description all unavailable."
                    ) from exc

        body = format_summary_body(summary_obj)

        # Strictly enforce max_body_chars (default 500)
        if len(body) > config.max_body_chars:
            logger.info(
                "Summary body for %s is %d chars (> %d); compressing...",
                video.video_id,
                len(body),
                config.max_body_chars,
            )
            body = self._compress_body(body, config.max_body_chars)

        if len(body) > config.max_body_chars:
            body = body[: config.max_body_chars - 1].rstrip() + "…"

        logger.info(
            "Final summary body length for %s: %d / %d chars",
            video.video_id,
            len(body),
            config.max_body_chars,
        )
        return body
