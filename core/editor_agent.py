"""Editor-in-Chief Agent: coordinates across all 4 section agents and produces the final edition."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from core.editorial_models import (
    CuratedArticle,
    DroppedArticleRecord,
    EditorAgentConfig,
    EditorialEdition,
    SectionAgentConfig,
    SectionArticleDraft,
    SectionDeskReport,
)
from core.token_tracker import record_token_usage

logger = logging.getLogger(__name__)


class ApprovedArticleDecisionLLM(BaseModel):
    """Editorial decision for a single approved article."""

    video_id: str = Field(description="최종 채택된 영상의 정확한 video_id")
    final_section_id: str = Field(
        description=(
            "최종 배치될 섹션 ID (반드시 'finance_markets', 'ai_tech', "
            "'hyperscalers', 'geopolitics' 중 하나)"
        )
    )
    section_rank: int = Field(
        ge=1,
        le=10,
        description="해당 섹션 내 게재 우선순위 (1이 가장 중요)",
    )
    editor_score: int = Field(
        ge=1,
        le=100,
        description="편집장 최종 종합 평점 (1~100, 조회수가 아닌 발언자 권위와 통찰 깊이 기준)",
    )
    speaker_or_institution: str = Field(
        description=(
            "영상의 핵심 1차 발언자 또는 권위 기관명 (예: 'Howard Marks (Oaktree Capital)', "
            "'Jensen Huang (NVIDIA)', 'CSIS', 'Demis Hassabis (Google DeepMind)')"
        )
    )
    authority_tier: Literal["S", "A", "B", "REJECT"] = Field(
        description=(
            "발언자/채널 권위 등급: "
            "'S'=글로벌 핵심 리더·빅테크 CEO·석학·1티어 기관장 직접 발언, "
            "'A'=글로벌 IB/싱크탱크 수석 연구원·저명 투자자/연구자 1차 인터뷰·브리핑, "
            "'B'=검증된 전문 경제/테크 정론지(Bloomberg/CNBC/FT 등) 공식 1차 보도·대담, "
            "'REJECT'=듣보잡·일반 개인 유튜버·2차 짜깁기/요약/클릭베이트 채널 (승인 불가)"
        )
    )
    editor_note: str = Field(
        description=(
            "편집장의 관점에서 이 기사가 이번 주 신문에 실려야 하는 이유와 "
            "다른 섹션과의 연결점을 짚는 한줄평 (한국어 1문장, 35~85자)"
        )
    )
    cross_themes: list[str] = Field(
        description="이번 주 신문을 관통하는 교차 테마 태그 1~2개 (짧은 한국어 태그)"
    )


class DroppedArticleDecisionLLM(BaseModel):
    """Editorial decision for a held/dropped article draft."""

    video_id: str = Field(description="보류/탈락된 영상의 정확한 video_id")
    drop_category: Literal[
        "unverified_source",
        "duplicate",
        "overlap",
        "lower_impact",
        "off_topic",
        "quota",
    ] = Field(description="탈락 사유 분류 (듣보잡/비권위 채널은 반드시 'unverified_source')")
    reason: str = Field(description="보류/탈락 사유 설명 (한국어 1문장, 25~80자)")


class EditorialBoardDecisionLLM(BaseModel):
    """Complete structured decision from the Editor-in-Chief agent."""

    edition_headline: str = Field(
        description=(
            "이번 주 주간 신문 전체를 관통하는 1면 대제목 (한국어, 18~38자). "
            "4개 섹션의 핵심 흐름을 압축한 FT 스타일 타이틀."
        )
    )
    editors_note: str = Field(
        description=(
            "편집장의 말 / 주간 사설 (한국어 3~4문장, 220~380자). "
            "금융·주식시장, AI 기술, 하이퍼스케일러, 지정학 4개 섹션이 이번 주 어떻게 "
            "맞물려 움직였는지 거시적 통찰을 제시."
        )
    )
    cross_section_themes: list[str] = Field(
        description="이번 주 4개 섹션을 관통하는 핵심 교차 테마 3~5개 (짧은 한국어 태그)"
    )
    coordination_summary: str = Field(
        description=(
            "편집회의 조율 요약 (한국어 1~2문장, 70~150자). "
            "중복 제거, 섹션 재배치, 1면 선정 기준 등 편집장 조율 내역 요약."
        )
    )
    lead_video_id: str = Field(
        description="1면 톱기사(Lead Story)로 선정된 단 1개의 video_id (approved_articles에 반드시 포함)"
    )
    front_highlight_video_ids: list[str] = Field(
        description=(
            "1면 주요기사(Front Page Highlights)로 선정된 3개의 video_id "
            "(lead_video_id와 중복 불가, 가급적 서로 다른 섹션을 대표)"
        )
    )
    approved_articles: list[ApprovedArticleDecisionLLM] = Field(
        description="최종 게재 승인된 기사 목록 (중복 video_id 절대 금지)"
    )
    dropped_articles: list[DroppedArticleDecisionLLM] = Field(
        description="중복·주제 겹침·영향력 열세 등으로 보류/탈락된 기사 목록"
    )


class EditorInChiefAgent:
    """Coordinates drafts from all section agents and compiles the final newspaper edition."""

    def __init__(
        self,
        config: EditorAgentConfig,
        section_configs: list[SectionAgentConfig],
        gemini_api_key: str,
        model: str = "gemini-2.5-flash",
    ) -> None:
        clean_key = (gemini_api_key or "").strip()
        if not clean_key or clean_key == "your_gemini_api_key_here":
            raise ValueError("Valid GEMINI_API_KEY is required.")
        self.config = config
        self.section_map: dict[str, SectionAgentConfig] = {
            s.id: s for s in section_configs
        }
        self.section_order: list[str] = [s.id for s in section_configs]
        self.client = genai.Client(api_key=clean_key)
        self.model = model

    def _build_editorial_prompt(
        self,
        reports: list[SectionDeskReport],
    ) -> str:
        sections_desc = ", ".join(
            f"'{s.id}'({s.section_name})" for s in self.section_map.values()
        )
        blocks: list[str] = []
        for report in reports:
            blocks.append(
                f"\n### [{report.section_id}] {report.section_name} ({report.agent_name})\n"
                f"- 후보 수집: {report.candidates_discovered}개 → 에이전트 선별 제출: {report.candidates_selected}개\n"
                f"- 데스크 동향: {report.desk_brief}"
            )
            for idx, d in enumerate(report.drafts, start=1):
                blocks.append(
                    f"  {idx}. video_id={d.video_id} | 제출섹션={d.section_id} | 채널={d.channel_name} | "
                    f"권위검증={d.authority_match} ({d.authority_type}) | 에이전트점수={d.impact_score}\n"
                    f"     원본제목: {d.original_title}\n"
                    f"     헤드라인: {d.headline}\n"
                    f"     부제: {d.subheadline}\n"
                    f"     요약: {d.executive_summary}\n"
                    f"     핵심시사점: {d.key_takeaway}\n"
                    f"     키워드: {', '.join(d.keywords)}\n"
                    f"     선별사유: {d.selection_reason}"
                )

        return (
            f"{self.config.persona}\n\n"
            f"아래는 4개 섹션 데스크 에이전트가 이번 주 주간 신문을 위해 제출한 모든 기사 초안입니다.\n"
            f"유효한 섹션 ID 목록: {sections_desc}\n\n"
            f"[편집장 조율 및 최종 선별 규칙 — Zero 듣보잡 원칙]\n"
            f"1. 최우선 권위 심사(듣보잡 필터링): 채널명·원본제목·발언자를 냉정하게 검증하세요. "
            f"익명/개인 유튜버, 재가공/클립/요약/리액션 채널, 검증되지 않은 화자(듣보잡)가 유명인 이름만 빌려 해설하는 영상은 "
            f"예외 없이 dropped_articles(drop_category='unverified_source')로 탈락시키세요. "
            f"오직 권위 있는 연사 본인이 운영하거나 직접 출연해 발언하는 1차 영상, 또는 글로벌 1티어 기관/정론지 공식 영상만 approved_articles에 넣으세요.\n"
            f"2. 중복 제거: 동일한 video_id가 여러 섹션에 제출되었다면 반드시 단 1개의 가장 적합한 final_section_id에만 승인하고, 중복 제출분은 dropped_articles(drop_category='duplicate')에 기록하세요.\n"
            f"3. 주제 겹침/재배치: 유사한 뉴스를 다루는 겹치는 영상 중 가장 권위 있고 깊이 있는 1차 발언만 채택하고, 다른 섹션에 더 잘 어울리는 기사는 final_section_id를 변경해 재배치하세요.\n"
            f"4. 섹션 균형: 각 섹션별로 최대 {self.config.max_articles_per_section}개의 최정예 기사를 최종 승인하되, 권위 기준을 통과한 기사가 적으면 억지로 듣보잡을 채우지 말고 검증된 기사만 실으세요.\n"
            f"5. 1면 배치: approved_articles 중에서 이번 주 전체를 대표하는 단 1개의 lead_video_id(1면 톱기사)와, 가급적 나머지 3개 섹션을 각각 대표하는 {self.config.front_page_highlight_count}개의 front_highlight_video_ids(1면 주요기사)를 선정하세요.\n"
            f"6. 모든 제출된 video_id는 approved_articles 또는 dropped_articles 중 하나에 반영되어야 합니다.\n"
            f"7. editors_note(편집장의 말)는 4개 섹션의 이슈가 하나의 거대한 흐름으로 어떻게 연결되는지 통찰력 있게 서술하세요.\n"
            + "\n".join(blocks)
        )

    def curate_edition(
        self,
        reports: list[SectionDeskReport],
        days: int = 7,
    ) -> EditorialEdition:
        """Run the Editor-in-Chief board review and assemble the final EditorialEdition."""
        logger.info("=== [%s] 최종 편집회의 시작 ===", self.config.name)

        # Index all submitted drafts (handle exact video_id duplicates across sections)
        all_submissions: list[SectionArticleDraft] = [
            draft for report in reports for draft in report.drafts
        ]
        if not all_submissions:
            return EditorialEdition(
                publication_title=self.config.publication_title,
                publication_subtitle=self.config.publication_subtitle,
                days=days,
                edition_headline="이번 주 수집된 기사가 없습니다",
                editors_note="이번 주 4개 섹션 에이전트가 수집한 기사가 없어 지면을 구성하지 못했습니다.",
                section_reports=reports,
            )

        # Map video_id -> list of drafts submitted (possibly by >1 section)
        drafts_by_vid: dict[str, list[SectionArticleDraft]] = {}
        for d in all_submissions:
            drafts_by_vid.setdefault(d.video_id, []).append(d)

        prompt = self._build_editorial_prompt(reports)
        resp = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=EditorialBoardDecisionLLM,
                temperature=0.25,
            ),
        )
        record_token_usage(
            project="Youtube-Curation-weekly",
            stage="editorial_editor_in_chief",
            model=self.model,
            response=resp,
            input_mode="text",
        )
        decision: EditorialBoardDecisionLLM | None = resp.parsed
        if decision is None:
            raise RuntimeError("Empty structured response from Editor-in-Chief agent.")

        # Build deduplicated approved articles with section quota enforcement
        approved_by_vid: dict[str, CuratedArticle] = {}
        section_buckets: dict[str, list[CuratedArticle]] = {
            sid: [] for sid in self.section_order
        }
        dropped: list[DroppedArticleRecord] = []
        dropped_vids: set[str] = set()

        # Sort LLM approved list by section_rank then editor_score descending
        sorted_decisions = sorted(
            decision.approved_articles,
            key=lambda a: (a.section_rank, -a.editor_score),
        )

        for item in sorted_decisions:
            vid = item.video_id.strip()
            if vid not in drafts_by_vid or vid in approved_by_vid:
                continue

            # Pick matching section draft if submitted there, otherwise highest-impact draft
            sub_list = drafts_by_vid[vid]
            final_sec_id = (
                item.final_section_id
                if item.final_section_id in self.section_map
                else sub_list[0].section_id
            )
            chosen_draft = next(
                (d for d in sub_list if d.section_id == final_sec_id),
                max(sub_list, key=lambda d: d.impact_score),
            )

            # Hard safety gate: if editor marked authority_tier == 'REJECT', force drop!
            if item.authority_tier == "REJECT":
                dropped.append(
                    DroppedArticleRecord(
                        video_id=vid,
                        headline=chosen_draft.headline,
                        channel_name=chosen_draft.channel_name,
                        submitted_section_name=chosen_draft.section_name,
                        reason=item.editor_note.strip()
                        or "권위 있는 1차 연사/기관으로 검증되지 않아 편집장 직권 탈락",
                        drop_category="unverified_source",
                    )
                )
                dropped_vids.add(vid)
                continue

            # Enforce per-section cap
            if len(section_buckets[final_sec_id]) >= self.config.max_articles_per_section:
                dropped.append(
                    DroppedArticleRecord(
                        video_id=vid,
                        headline=chosen_draft.headline,
                        channel_name=chosen_draft.channel_name,
                        submitted_section_name=chosen_draft.section_name,
                        reason=f"섹션 최대 게재 수({self.config.max_articles_per_section}건) 초과로 지면 보류",
                        drop_category="quota",
                    )
                )
                dropped_vids.add(vid)
                continue

            sec_cfg = self.section_map[final_sec_id]
            reassigned_from = (
                chosen_draft.section_name
                if chosen_draft.section_id != final_sec_id
                else None
            )

            curated = CuratedArticle(
                draft=chosen_draft,
                final_section_id=final_sec_id,
                final_section_name=sec_cfg.section_name,
                final_section_name_en=sec_cfg.section_name_en,
                final_accent_color=sec_cfg.accent_color,
                placement="section",
                section_rank=len(section_buckets[final_sec_id]) + 1,
                editor_score=item.editor_score,
                speaker_or_institution=(
                    item.speaker_or_institution.strip() or chosen_draft.channel_name
                ),
                authority_tier=item.authority_tier,
                editor_note=item.editor_note.strip(),
                cross_themes=[
                    t.strip().lstrip("#") for t in item.cross_themes if t and t.strip()
                ][:2],
                reassigned_from_section=reassigned_from,
            )
            approved_by_vid[vid] = curated
            section_buckets[final_sec_id].append(curated)

            # Record cross-section duplicate submissions as resolved duplicates
            for dup_draft in sub_list:
                if dup_draft.section_id != chosen_draft.section_id:
                    dropped.append(
                        DroppedArticleRecord(
                            video_id=vid,
                            headline=dup_draft.headline,
                            channel_name=dup_draft.channel_name,
                            submitted_section_name=dup_draft.section_name,
                            reason=f"'{sec_cfg.section_name}' 섹션과 중복 제출되어 단일 섹션으로 통합 배치",
                            drop_category="duplicate",
                        )
                    )

        # Record LLM-specified dropped articles
        for d_item in decision.dropped_articles:
            vid = d_item.video_id.strip()
            if vid in approved_by_vid or vid in dropped_vids or vid not in drafts_by_vid:
                continue
            ref = drafts_by_vid[vid][0]
            dropped.append(
                DroppedArticleRecord(
                    video_id=vid,
                    headline=ref.headline,
                    channel_name=ref.channel_name,
                    submitted_section_name=ref.section_name,
                    reason=d_item.reason.strip(),
                    drop_category=d_item.drop_category,
                )
            )
            dropped_vids.add(vid)

        # Catch any unmentioned submissions
        for vid, sub_list in drafts_by_vid.items():
            if vid not in approved_by_vid and vid not in dropped_vids:
                ref = sub_list[0]
                dropped.append(
                    DroppedArticleRecord(
                        video_id=vid,
                        headline=ref.headline,
                        channel_name=ref.channel_name,
                        submitted_section_name=ref.section_name,
                        reason="편집회의 최종 선별 과정에서 지면 우선순위 조정으로 보류",
                        drop_category="lower_impact",
                    )
                )
                dropped_vids.add(vid)

        # Ensure Lead Story & Front Page Highlights are valid
        all_approved = list(approved_by_vid.values())
        all_approved.sort(
            key=lambda a: (a.editor_score, a.draft.impact_score, a.draft.view_count),
            reverse=True,
        )

        lead_vid = decision.lead_video_id.strip()
        lead_article = approved_by_vid.get(lead_vid) or (
            all_approved[0] if all_approved else None
        )
        if lead_article is not None:
            lead_article.placement = "lead"

        front_highlights: list[CuratedArticle] = []
        used_front_vids = {lead_article.draft.video_id} if lead_article else set()

        for h_vid in decision.front_highlight_video_ids:
            clean_vid = h_vid.strip()
            if clean_vid in approved_by_vid and clean_vid not in used_front_vids:
                art = approved_by_vid[clean_vid]
                art.placement = "front_highlight"
                front_highlights.append(art)
                used_front_vids.add(clean_vid)
            if len(front_highlights) >= self.config.front_page_highlight_count:
                break

        # Top up front highlights from remaining sections if fewer than target
        if len(front_highlights) < self.config.front_page_highlight_count:
            represented_secs = {
                a.final_section_id
                for a in ([lead_article] if lead_article else []) + front_highlights
            }
            for art in all_approved:
                if art.draft.video_id in used_front_vids:
                    continue
                if art.final_section_id not in represented_secs:
                    art.placement = "front_highlight"
                    front_highlights.append(art)
                    used_front_vids.add(art.draft.video_id)
                    represented_secs.add(art.final_section_id)
                if len(front_highlights) >= self.config.front_page_highlight_count:
                    break

        # Sort articles inside each section by rank & editor_score
        for sid in self.section_order:
            section_buckets[sid].sort(
                key=lambda a: (a.section_rank, -a.editor_score)
            )

        logger.info(
            "=== 편집회의 완료: 최종 승인 %d건, 보류/중복조율 %d건, 1면 톱기사='%s' ===",
            len(approved_by_vid),
            len(dropped),
            lead_article.draft.headline if lead_article else "N/A",
        )

        return EditorialEdition(
            publication_title=self.config.publication_title,
            publication_subtitle=self.config.publication_subtitle,
            generated_at=datetime.now(timezone.utc),
            days=days,
            edition_headline=decision.edition_headline.strip(),
            editors_note=decision.editors_note.strip(),
            cross_section_themes=[
                t.strip().lstrip("#")
                for t in decision.cross_section_themes
                if t and t.strip()
            ][:5],
            coordination_summary=decision.coordination_summary.strip(),
            lead_article=lead_article,
            front_highlights=front_highlights,
            sections=section_buckets,
            section_reports=reports,
            dropped_articles=dropped,
        )
