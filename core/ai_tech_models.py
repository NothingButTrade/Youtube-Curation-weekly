"""Data models for the Multi-Agent Weekly AI Technology Brief edition."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field

from core.editorial_models import AuthorityChannelConfig, SearchQueryConfig
from core.models import KeyTopic


class XHandleConfig(BaseModel):
    """Official X (Twitter) handle for frontier AI labs and speakers."""

    handle: str
    label: str = ""


class AITechEditorConfig(BaseModel):
    """Configuration for the AI Tech Brief Editor-in-Chief agent."""

    name: str = "AI 기술 총괄 편집장 에이전트 (AI Tech Editor-in-Chief)"
    max_videos: int = 8
    max_papers: int = 12
    front_highlight_count: int = 3
    featured_paper_count: int = 3
    persona: str


class AIVideoDeskConfig(BaseModel):
    """Configuration for the AI Technical Video Reporter Agent."""

    agent_name: str = "AI 기술 영상 데스크 에이전트"
    target_picks: int = 10
    min_duration_seconds: int = 180
    max_candidates: int = 40
    require_authority_match: bool = True
    front_highlight_count: int = 3
    persona: str
    selection_criteria: str
    authority_channels: list[AuthorityChannelConfig] = Field(default_factory=list)
    authority_speakers: list[str] = Field(default_factory=list)
    search_queries: list[SearchQueryConfig] = Field(default_factory=list)
    x_handles: list[XHandleConfig] = Field(default_factory=list)


class AIPaperDeskConfig(BaseModel):
    """Configuration for the AI Research Paper Reporter Agent."""

    agent_name: str = "AI 기술 논문 데스크 에이전트"
    target_picks: int = 14
    max_summary_chars: int = 1000
    arxiv_categories: list[str] = Field(default_factory=lambda: ["cs.AI", "cs.LG", "cs.CL", "cs.CV", "cs.RO"])
    arxiv_max_results: int = 35
    hf_max_results: int = 50
    priority_topics: list[str] = Field(default_factory=list)


class AITechBriefConfig(BaseModel):
    """Top-level YAML config for WEEKLY AI TECHNOLOGY BRIEF."""

    publication_title: str = "WEEKLY AI TECHNOLOGY BRIEF"
    publication_subtitle: str = (
        "프론티어 AI 랩(OpenAI · Anthropic · Google DeepMind · xAI) 전·현직 네임드 연사 기술 영상(YouTube·X) 및 최신 AI 기술 논문 멀티에이전트 주간 브리프"
    )
    accent_color: str = "#0D7680"
    editor_agent: AITechEditorConfig
    video_desk: AIVideoDeskConfig
    paper_desk: AIPaperDeskConfig


class AITechVideoArticle(BaseModel):
    """A curated frontier AI technical video article (YouTube or X)."""

    video_id: str
    platform: Literal["youtube", "x"] = "youtube"
    channel_name: str
    original_title: str
    url: str
    thumbnail: str = ""
    published_at: datetime
    duration_seconds: int = 0
    view_count: int = 0
    like_count: int = 0
    discovery_source: str = "authority_channel"
    authority_type: Literal["authority_channel", "speaker_appearance", "x_official", "unverified"] = "authority_channel"
    authority_match: str = ""
    speaker_or_institution: str = ""
    authority_tier: Literal["S", "A", "B"] = "A"
    placement: Literal["lead", "front_highlight", "section"] = "section"
    rank: int = 1
    impact_score: int = Field(default=85, ge=1, le=100)
    editor_score: int = Field(default=85, ge=1, le=100)
    selection_reason: str = ""
    editor_note: str = ""
    headline: str
    subheadline: str
    executive_summary: str
    key_topics: list[KeyTopic] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    key_takeaway: str = ""
    summarized_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DiscoveredPaper(BaseModel):
    """Raw AI research paper candidate from Hugging Face Daily Papers or arXiv."""

    arxiv_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    affiliation: str = ""
    abstract: str = ""
    published_at: datetime
    arxiv_url: str
    pdf_url: str
    project_url: str = ""
    github_url: str = ""
    categories: list[str] = Field(default_factory=list)
    upvotes: int = 0
    github_stars: int = 0
    source: Literal["huggingface", "arxiv", "both"] = "arxiv"


class CuratedPaper(BaseModel):
    """Curated & Editor-evaluated AI research paper (summary_ko strictly <= 1000 chars)."""

    arxiv_id: str
    title_ko: str
    title_en: str
    authors_short: str
    affiliation: str = ""
    category: str = "LLM·추론"
    published_at: datetime
    arxiv_url: str
    pdf_url: str
    project_url: str = ""
    github_url: str = ""
    upvotes: int = 0
    github_stars: int = 0
    source: Literal["huggingface", "arxiv", "both"] = "arxiv"
    impact_score: int = Field(default=85, ge=1, le=100)
    editor_score: int = Field(default=85, ge=1, le=100)
    rank: int = 1
    placement: Literal["featured", "standard"] = "standard"
    editor_note: str = ""
    one_line_takeaway: str = ""
    summary_ko: str
    key_contributions: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    summarized_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DeskFunnelReport(BaseModel):
    """Editorial board funnel summary for each desk agent (Videos / Papers)."""

    desk_id: Literal["ai_tech_videos", "ai_tech_papers"]
    desk_name: str
    agent_name: str
    candidates_discovered: int = 0
    candidates_submitted: int = 0
    final_approved: int = 0
    desk_brief: str = ""


class DroppedTechItem(BaseModel):
    """A video or paper draft dropped by the AI Tech Editor-in-Chief."""

    item_id: str
    item_type: Literal["video", "paper"]
    title: str
    source_name: str
    drop_category: Literal[
        "non_technical",
        "unverified_source",
        "duplicate",
        "overlap",
        "lower_impact",
        "quota",
    ] = "lower_impact"
    reason: str


class AITechBriefEdition(BaseModel):
    """Complete Multi-Agent Weekly AI Technology Brief edition coordinated by Editor-in-Chief."""

    publication_title: str = "WEEKLY AI TECHNOLOGY BRIEF"
    publication_subtitle: str = ""
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    days: int = 7
    edition_headline: str = ""
    editors_note: str = ""
    coordination_summary: str = ""
    video_desk_brief: str = ""
    paper_desk_brief: str = ""
    cross_themes: list[str] = Field(default_factory=list)
    videos_discovered: int = 0
    x_videos_discovered: int = 0
    papers_discovered: int = 0
    lead_video: Optional[AITechVideoArticle] = None
    front_highlights: list[AITechVideoArticle] = Field(default_factory=list)
    videos: list[AITechVideoArticle] = Field(default_factory=list)
    papers: list[CuratedPaper] = Field(default_factory=list)
    desk_reports: list[DeskFunnelReport] = Field(default_factory=list)
    dropped_items: list[DroppedTechItem] = Field(default_factory=list)
