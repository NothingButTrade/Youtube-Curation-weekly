"""Data models for agents, channels, videos, and summaries."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class ChannelConfig(BaseModel):
    name: str
    handle: str = ""
    channel_id: Optional[str] = None
    playlist_id: Optional[str] = None
    enabled: bool = True
    exclude_shorts: bool = True
    title_include_patterns: list[str] = Field(default_factory=list)
    title_exclude_patterns: list[str] = Field(default_factory=list)


class SummaryConfig(BaseModel):
    max_body_chars: int = 500
    language: str = "ko"
    persona: str = (
        "당신은 전문 리서치 애널리스트입니다. 핵심 메시지와 주요 주제, "
        "추천 시청 구간을 간결하고 명확하게 요약합니다."
    )


class AgentConfig(BaseModel):
    id: str
    name: str
    telegram_channel_name: str
    enabled: bool = True
    telegram_chat_id: Optional[str] = None
    telegram_bot_token_env: str = "TELEGRAM_BOT_TOKEN"
    summary: SummaryConfig = Field(default_factory=SummaryConfig)
    channels: list[ChannelConfig] = Field(default_factory=list)


class VideoItem(BaseModel):
    video_id: str
    title: str
    url: str
    channel_name: str
    channel_id: str
    published_at: datetime
    description: str = ""


class KeyTopic(BaseModel):
    timestamp: str = Field(
        description="해당 주제가 시작되는 영상 내 위치 타임스탬프 (반드시 'MM:SS' 또는 'HH:MM:SS' 형식, 예: '02:15')"
    )
    topic: str = Field(description="주요 주제 요약 (간결한 개조식 한 줄)")


class VideoSummary(BaseModel):
    executive_summary: str = Field(
        description="영상의 핵심 결론을 담은 Executive Summary (1~2문장)"
    )
    key_topics: list[KeyTopic] = Field(
        description="영상 내 시작 타임스탬프와 함께 주요 주제를 개조식으로 정리한 3~5개 항목"
    )
