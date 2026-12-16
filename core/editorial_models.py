"""Data models for the multi-agent editorial newspaper pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field

from core.models import KeyTopic


class SearchQueryConfig(BaseModel):
    """A single YouTube search query targeting authoritative speakers/talks."""

    query: str
    order: Literal["relevance", "date", "rating"] = "relevance"
    max_results: int = 8
    language: str = "en"


class AuthorityChannelConfig(BaseModel):
    """An official YouTube channel operated by an authoritative speaker or institution."""

    name: str
    channel_id: str
    speaker_label: str = ""
    max_videos: int = 3


class SectionAgentConfig(BaseModel):
    """Configuration for an autonomous domain-specific reporter agent."""

    id: str
    section_name: str
    section_name_en: str
    accent_color: str = "#990F3D"
    agent_name: str
    enabled: bool = True
    target_picks: int = 5
    min_duration_seconds: int = 240
    max_candidates: int = 24
    require_authority_match: bool = True
    persona: str
    selection_criteria: str
    authority_channels: list[AuthorityChannelConfig] = Field(default_factory=list)
    authority_speakers: list[str] = Field(default_factory=list)
    search_queries: list[SearchQueryConfig] = Field(default_factory=list)


class EditorAgentConfig(BaseModel):
    """Configuration for the Editor-in-Chief agent."""

    id: str = "editor_in_chief"
    name: str = "주간 신문 편집장 에이전트 (Editor-in-Chief)"
    publication_title: str = "THE WEEKLY EDITORIAL BRIEFING"
    publication_subtitle: str = (
        "권위 있는 글로벌 연사·기관의 1차 발언만 엄선한 AI 멀티 에이전트 주간 신문"
    )
    max_articles_per_section: int = 4
    front_page_highlight_count: int = 3
    persona: str


class DiscoveredVideo(BaseModel):
    """A YouTube video candidate verified for authority and Shorts exclusion."""

    video_id: str
    title: str
    url: str
    channel_name: str
    channel_id: str
    published_at: datetime
    description: str = ""
    duration_seconds: int = 0
    view_count: int = 0
    like_count: int = 0
    comment_count: int = 0
    discovery_source: str = "authority_channel"  # "authority_channel" or "speaker_search"
    discovery_query: str = ""
    authority_type: Literal["authority_channel", "speaker_appearance", "unverified"] = (
        "authority_channel"
    )
    authority_match: str = ""


class SectionArticleDraft(BaseModel):
    """A curated & summarized article draft submitted by a section reporter agent."""

    video_id: str
    section_id: str
    section_name: str
    section_name_en: str
    accent_color: str
    agent_name: str
    channel_name: str
    original_title: str
    url: str
    published_at: datetime
    duration_seconds: int = 0
    view_count: int = 0
    like_count: int = 0
    comment_count: int = 0
    discovery_source: str = "authority_channel"
    authority_type: Literal["authority_channel", "speaker_appearance", "unverified"] = (
        "authority_channel"
    )
    authority_match: str = ""
    # Reporter agent curation metadata
    impact_score: int = Field(default=80, ge=1, le=100)
    selection_reason: str = ""
    # FT-style article content
    headline: str
    subheadline: str
    executive_summary: str
    key_topics: list[KeyTopic] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    key_takeaway: str = ""
    summarized_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SectionDeskReport(BaseModel):
    """Summary of what a section reporter agent discovered and submitted."""

    section_id: str
    section_name: str
    section_name_en: str
    accent_color: str
    agent_name: str
    candidates_discovered: int
    candidates_selected: int
    desk_brief: str = ""
    drafts: list[SectionArticleDraft] = Field(default_factory=list)


class CuratedArticle(BaseModel):
    """Final approved article placed by the Editor-in-Chief into the newspaper."""

    draft: SectionArticleDraft
    final_section_id: str
    final_section_name: str
    final_section_name_en: str
    final_accent_color: str
    placement: Literal["lead", "front_highlight", "section"] = "section"
    section_rank: int = 1
    editor_score: int = Field(default=85, ge=1, le=100)
    speaker_or_institution: str = ""
    authority_tier: Literal["S", "A", "B"] = "A"
    editor_note: str = ""
    cross_themes: list[str] = Field(default_factory=list)
    reassigned_from_section: Optional[str] = None


class DroppedArticleRecord(BaseModel):
    """An article draft that was held/dropped during editorial review."""

    video_id: str
    headline: str
    channel_name: str
    submitted_section_name: str
    reason: str
    drop_category: Literal[
        "unverified_source",
        "duplicate",
        "overlap",
        "lower_impact",
        "off_topic",
        "quota",
    ] = "lower_impact"


class EditorialEdition(BaseModel):
    """Complete weekly newspaper edition coordinated by the Editor-in-Chief."""

    publication_title: str
    publication_subtitle: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    days: int = 7
    edition_headline: str
    editors_note: str
    cross_section_themes: list[str] = Field(default_factory=list)
    coordination_summary: str = ""
    lead_article: Optional[CuratedArticle] = None
    front_highlights: list[CuratedArticle] = Field(default_factory=list)
    sections: dict[str, list[CuratedArticle]] = Field(default_factory=dict)
    section_reports: list[SectionDeskReport] = Field(default_factory=list)
    dropped_articles: list[DroppedArticleRecord] = Field(default_factory=list)
