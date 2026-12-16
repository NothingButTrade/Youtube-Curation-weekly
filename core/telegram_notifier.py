"""Telegram Bot API notifier for formatted YouTube summary alerts."""

from __future__ import annotations

import html
import logging
import re
from datetime import timezone, timedelta

import httpx

from core.models import VideoItem

logger = logging.getLogger(__name__)

KST = timezone(timedelta(hours=9))

# Matches [MM:SS], [HH:MM:SS], or range [MM:SS~MM:SS] inside escaped summary text
_TIMESTAMP_BRACKET_RE = re.compile(
    r"\[(?P<start>(?:\d{1,2}:)?\d{1,2}:\d{2})(?P<rest>(?:\s*[~\-]\s*(?:\d{1,2}:)?\d{1,2}:\d{2})?)\]"
)


def _timestamp_to_seconds(ts: str) -> int:
    parts = [int(p) for p in ts.strip().split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return 0


def _linkify_timestamps(escaped_body: str, video_id: str) -> str:
    """Turn [MM:SS] / [HH:MM:SS] markers into clickable YouTube timestamp links."""
    base_url = f"https://www.youtube.com/watch?v={html.escape(video_id)}"

    def _replace(match: re.Match[str]) -> str:
        start_ts = match.group("start")
        rest = match.group("rest") or ""
        seconds = _timestamp_to_seconds(start_ts)
        label = f"[{start_ts}{rest}]"
        return f'<a href="{base_url}&amp;t={seconds}s">{label}</a>'

    return _TIMESTAMP_BRACKET_RE.sub(_replace, escaped_body)


class TelegramNotifier:
    """Sends HTML-formatted messages to a Telegram chat or channel."""

    def __init__(
        self,
        bot_token: str,
        default_chat_id: str,
        timeout_seconds: float = 15.0,
    ) -> None:
        if not bot_token:
            raise ValueError("TELEGRAM_BOT_TOKEN is required.")
        self.bot_token = bot_token.strip()
        self.default_chat_id = str(default_chat_id).strip()
        self.timeout_seconds = timeout_seconds
        self.api_base = f"https://api.telegram.org/bot{self.bot_token}"

    def format_video_message(
        self,
        telegram_channel_name: str,
        video: VideoItem,
        summary_body: str,
    ) -> str:
        """Assemble the final Telegram HTML message (summary_body is <= 500 chars)."""
        pub_kst = video.published_at.astimezone(KST).strftime("%Y-%m-%d %H:%M KST")
        header = (
            f"📺 <b>[{html.escape(telegram_channel_name)}] {html.escape(video.channel_name)}</b>\n"
            f"🎬 <b>{html.escape(video.title)}</b>\n"
            f"🕒 {pub_kst}"
        )
        body_escaped = _linkify_timestamps(html.escape(summary_body), video.video_id)
        footer = f'🔗 <a href="{html.escape(video.url)}">유튜브 영상 바로가기</a>'
        return f"{header}\n\n{body_escaped}\n\n{footer}"

    def send_message(
        self,
        text: str,
        chat_id: str | None = None,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = False,
    ) -> dict:
        target_chat_id = str(chat_id or self.default_chat_id).strip()
        if not target_chat_id:
            raise ValueError("TELEGRAM_CHAT_ID is required.")

        url = f"{self.api_base}/sendMessage"
        payload = {
            "chat_id": target_chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_web_page_preview,
        }
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.post(url, json=payload)
            if resp.status_code >= 400:
                logger.error("Telegram API error (%s): %s", resp.status_code, resp.text)
            resp.raise_for_status()
            return resp.json()

    def send_video_summary(
        self,
        telegram_channel_name: str,
        video: VideoItem,
        summary_body: str,
        chat_id: str | None = None,
    ) -> dict:
        msg = self.format_video_message(telegram_channel_name, video, summary_body)
        return self.send_message(msg, chat_id=chat_id, parse_mode="HTML")

    def send_alert(self, message: str, chat_id: str | None = None) -> None:
        """Send an operational alert (e.g., orchestrator error notification)."""
        try:
            self.send_message(
                f"⚠️ <b>[Agent Orchestrator 알림]</b>\n{html.escape(message)}",
                chat_id=chat_id,
                parse_mode="HTML",
                disable_web_page_preview=True,
            )
        except Exception as exc:
            logger.error("Failed to send Telegram alert: %s", exc)

    def send_heartbeat(
        self,
        telegram_channel_name: str,
        channels_checked: int,
        sent_last_24h: int,
        errors_count: int,
        now_kst_str: str,
        chat_id: str | None = None,
    ) -> dict:
        """Send a concise daily survival/healthcheck notification."""
        status_line = (
            "정상 가동 중 (신규 영상 등록 시 자동 요약 발송)"
            if errors_count == 0
            else f"주의: 최근 실행 오류 {errors_count}건 발생"
        )
        text = (
            f"💚 <b>[{html.escape(telegram_channel_name)}] 일일 정상 가동 알림</b>\n"
            f"🕒 {html.escape(now_kst_str)}\n"
            f"• 모니터링 채널: {channels_checked}개\n"
            f"• 최근 24시간 요약 발송: {sent_last_24h}건\n"
            f"• 상태: {html.escape(status_line)}"
        )
        return self.send_message(
            text,
            chat_id=chat_id,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
