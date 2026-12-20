"""Financial Times-inspired Multi-Agent Weekly Editorial Newspaper HTML Renderer."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.editorial_models import CuratedArticle, EditorialEdition
from core.newspaper_summarizer import normalize_timestamp, timestamp_to_seconds

KST = timezone(timedelta(hours=9))


def _format_views_ko(views: int) -> str:
    if views >= 100_000_000:
        return f"{views / 100_000_000:.1f}억회"
    if views >= 10_000:
        return f"{views / 10_000:.1f}만회"
    if views >= 1_000:
        return f"{views / 1_000:.1f}천회"
    return f"{views:,}회"


def _format_duration(seconds: int) -> str:
    if seconds <= 0:
        return ""
    hours, rem = divmod(seconds, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def _serialize_curated(art: CuratedArticle) -> dict:
    d = art.draft
    pub_kst = d.published_at.astimezone(KST)
    topics_data = []
    for t in d.key_topics:
        sec = timestamp_to_seconds(t.timestamp)
        ts_label = normalize_timestamp(t.timestamp)
        topics_data.append(
            {
                "timestamp": ts_label,
                "seconds": sec,
                "url": f"https://www.youtube.com/watch?v={d.video_id}&t={sec}s",
                "topic": t.topic,
            }
        )
    return {
        "video_id": d.video_id,
        "section_id": art.final_section_id,
        "section_name": art.final_section_name,
        "section_name_en": art.final_section_name_en,
        "accent_color": art.final_accent_color,
        "submitted_section_name": d.section_name,
        "reassigned_from": art.reassigned_from_section,
        "agent_name": d.agent_name,
        "channel_name": d.channel_name,
        "original_title": d.original_title,
        "url": d.url,
        "thumbnail": f"https://i.ytimg.com/vi/{d.video_id}/hqdefault.jpg",
        "published_iso": pub_kst.isoformat(),
        "published_date": pub_kst.strftime("%Y.%m.%d"),
        "published_short": pub_kst.strftime("%m월 %d일"),
        "duration_seconds": d.duration_seconds,
        "duration_label": _format_duration(d.duration_seconds),
        "view_count": d.view_count,
        "view_label": _format_views_ko(d.view_count),
        "like_count": d.like_count,
        "discovery_source": d.discovery_source,
        "authority_type": d.authority_type,
        "authority_match": d.authority_match,
        "speaker_or_institution": art.speaker_or_institution or d.channel_name,
        "authority_tier": art.authority_tier,
        "placement": art.placement,
        "section_rank": art.section_rank,
        "impact_score": d.impact_score,
        "editor_score": art.editor_score,
        "selection_reason": d.selection_reason,
        "editor_note": art.editor_note,
        "headline": d.headline,
        "subheadline": d.subheadline,
        "executive_summary": d.executive_summary,
        "key_takeaway": d.key_takeaway,
        "key_topics": topics_data,
        "keywords": d.keywords,
        "cross_themes": art.cross_themes,
    }


def render_editorial_newspaper_html(edition: EditorialEdition) -> str:
    """Render a standalone FT-style Multi-Agent Editorial Weekly Newspaper HTML page."""
    now_kst = edition.generated_at.astimezone(KST)
    start_kst = now_kst - timedelta(days=edition.days)
    _, iso_week, _ = now_kst.isocalendar()

    date_range_str = (
        f"{start_kst.strftime('%Y년 %m월 %d일')} — {now_kst.strftime('%Y년 %m월 %d일')}"
    )
    generated_str = now_kst.strftime("%Y.%m.%d %H:%M KST")

    total_discovered = sum(r.candidates_discovered for r in edition.section_reports)
    total_submitted = sum(r.candidates_selected for r in edition.section_reports)
    total_approved = sum(len(items) for items in edition.sections.values())
    section_count = len(edition.section_reports)
    section_names_joined = " / ".join(r.section_name for r in edition.section_reports) or "금융·주식시장 / 하이퍼스케일러 / 지정학"

    sections_payload = []
    for rep in edition.section_reports:
        approved_items = edition.sections.get(rep.section_id, [])
        sections_payload.append(
            {
                "section_id": rep.section_id,
                "section_name": rep.section_name,
                "section_name_en": rep.section_name_en,
                "accent_color": rep.accent_color,
                "agent_name": rep.agent_name,
                "candidates_discovered": rep.candidates_discovered,
                "candidates_selected": rep.candidates_selected,
                "final_approved": len(approved_items),
                "desk_brief": rep.desk_brief,
                "articles": [_serialize_curated(a) for a in approved_items],
            }
        )

    edition_payload = {
        "publication_title": edition.publication_title,
        "publication_subtitle": edition.publication_subtitle,
        "issue_number": iso_week,
        "date_range": date_range_str,
        "generated_at": generated_str,
        "days": edition.days,
        "edition_headline": edition.edition_headline,
        "editors_note": edition.editors_note,
        "cross_section_themes": edition.cross_section_themes,
        "coordination_summary": edition.coordination_summary,
        "stats": {
            "total_discovered": total_discovered,
            "total_submitted": total_submitted,
            "total_approved": total_approved,
            "total_dropped": len(edition.dropped_articles),
        },
        "lead_article": (
            _serialize_curated(edition.lead_article) if edition.lead_article else None
        ),
        "front_highlights": [
            _serialize_curated(a) for a in edition.front_highlights
        ],
        "sections": sections_payload,
        "dropped_articles": [
            d.model_dump(mode="json") for d in edition.dropped_articles
        ],
    }

    edition_json = json.dumps(edition_payload, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="ko" data-theme="ft">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{edition.publication_title} — 경제 · 지정학 · AI 산업 큐레이션 브리프</title>
  <script>
    (function () {{
      try {{
        var saved = localStorage.getItem('yc_theme');
        if (saved === 'wsj' || saved === 'ft') {{
          document.documentElement.setAttribute('data-theme', saved);
        }}
      }} catch (e) {{}}
    }})();
  </script>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@500;600;700&family=Cormorant+Garamond:ital,wght@0,600;0,700;1,600&family=DM+Sans:wght@400;500;700&family=Gothic+A1:wght@400;600;700&family=Gowun+Batang:wght@400;700&family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,600;0,6..72,700;1,6..72,400&family=Noto+Sans+KR:wght@400;500;600;700&family=Noto+Serif+KR:wght@400;700;900&family=Playfair:ital,opsz,wdth,wght@0,5..1200,87.5,700;0,5..1200,87.5,900&display=swap" rel="stylesheet" />
  <style>
    :root,
    html[data-theme="ft"] {{
      --ft-paper: #FFF1E5;
      --ft-paper-light: #FFF8F2;
      --ft-wheat: #F2DFCE;
      --ft-wheat-dark: #E6D0BC;
      --ft-ink: #1A1816;
      --ft-body: #33302E;
      --ft-muted: #66605C;
      --ft-rule: #CCC1B7;
      --ft-rule-dark: #33302E;
      --ft-claret: #990F3D;
      --ft-claret-soft: #F7DFE6;
      --ft-oxford: #0D7680;
      --ft-oxford-soft: #DCEEEF;
      --ft-slate: #262A33;
      --ft-gold: #8A6518;
      --ft-cobalt: #2E5A88;

      --font-display: 'Playfair Display', 'Noto Serif KR', Georgia, serif;
      --font-serif: 'Noto Serif KR', Georgia, 'Times New Roman', serif;
      --font-sans: 'Noto Sans KR', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    }}

    * {{ box-sizing: border-box; margin: 0; padding: 0; }}

    body {{
      background-color: var(--ft-paper);
      color: var(--ft-body);
      font-family: var(--font-serif);
      line-height: 1.65;
      -webkit-font-smoothing: antialiased;
    }}

    a {{ color: inherit; text-decoration: none; }}

    /* Edition Switcher Bar (shared across Hub & Editions) */
    .edition-switcher {{
      background-color: #1A1D24;
      border-bottom: 1px solid #3A3F4B;
      font-family: var(--font-sans);
      font-size: 12.5px;
      padding: 0 20px;
    }}

    .edition-switcher-inner {{
      max-width: 1380px;
      margin: 0 auto;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }}

    .edition-switcher-brand {{
      color: #CCC1B7;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      font-size: 11px;
      padding: 9px 0;
    }}

    .edition-switcher-left {{
      display: flex;
      align-items: center;
      gap: 14px;
      flex-wrap: wrap;
    }}

    .edition-switcher-right {{
      display: flex;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
      margin-left: auto;
    }}

    .edition-switcher-nav {{
      display: flex;
      align-items: stretch;
      gap: 4px;
      flex-wrap: wrap;
    }}

    .edition-switcher-link {{
      color: #D8CFC7;
      text-decoration: none;
      padding: 9px 14px;
      font-weight: 500;
      border-bottom: 3px solid transparent;
      transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
    }}

    .edition-switcher-link:hover {{
      color: #FFF1E5;
      background-color: rgba(255, 241, 229, 0.08);
    }}

    .edition-switcher-link.active {{
      color: #FFF1E5;
      font-weight: 700;
      border-bottom-color: var(--ft-claret);
      background-color: rgba(153, 15, 61, 0.22);
    }}

    @media print {{
      .edition-switcher, .top-bar {{
        display: none !important;
      }}
    }}

    /* Top Utility Bar */
    .top-bar {{
      background: var(--ft-slate);
      color: #F2DFCE;
      font-family: var(--font-sans);
      font-size: 12px;
      padding: 8px 20px;
      border-bottom: 2px solid var(--ft-claret);
    }}
    .top-bar-inner {{
      max-width: 1380px;
      margin: 0 auto;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
    }}
    .pipeline-pill {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      background: rgba(255, 241, 229, 0.12);
      padding: 3px 10px;
      border-radius: 2px;
      font-weight: 500;
    }}
    .pipeline-pill strong {{ color: #FFF8F2; }}

    /* Masthead */
    .masthead {{
      max-width: 1380px;
      margin: 0 auto;
      padding: 26px 20px 18px;
      text-align: center;
      border-bottom: 4px double var(--ft-rule-dark);
    }}
    .masthead-kicker {{
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      color: var(--ft-claret);
      margin-bottom: 6px;
    }}
    .masthead-title {{
      font-family: var(--font-display);
      font-size: clamp(28px, 4.2vw, 52px);
      font-weight: 900;
      letter-spacing: 0.04em;
      color: var(--ft-ink);
      line-height: 1.1;
    }}
    .masthead-sub {{
      font-family: var(--font-sans);
      font-size: 13px;
      color: var(--ft-muted);
      margin-top: 8px;
    }}
    .masthead-meta {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 16px;
      padding-top: 10px;
      border-top: 1px solid var(--ft-rule);
      font-family: var(--font-sans);
      font-size: 12px;
      color: var(--ft-muted);
    }}
    .edition-banner {{
      margin-top: 14px;
      padding: 12px 18px;
      background: var(--ft-wheat);
      border-top: 1px solid var(--ft-rule-dark);
      border-bottom: 1px solid var(--ft-rule-dark);
      font-family: var(--font-serif);
      font-size: clamp(18px, 2.2vw, 25px);
      font-weight: 900;
      color: var(--ft-ink);
    }}

    /* Sticky Section Nav + Filter Toolbar */
    .nav-wrap {{
      position: sticky;
      top: 0;
      z-index: 40;
      background: rgba(255, 241, 229, 0.96);
      backdrop-filter: blur(6px);
      border-bottom: 1px solid var(--ft-rule);
    }}
    .nav-inner {{
      max-width: 1380px;
      margin: 0 auto;
      padding: 10px 20px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }}
    .nav-tabs {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .nav-tab {{
      font-family: var(--font-sans);
      font-size: 13px;
      font-weight: 600;
      padding: 6px 13px;
      border: 1px solid var(--ft-rule);
      background: var(--ft-paper-light);
      color: var(--ft-body);
      cursor: pointer;
      transition: all 0.15s ease;
    }}
    .nav-tab:hover {{ border-color: var(--ft-ink); }}
    .nav-tab.active {{
      background: var(--ft-slate);
      color: #FFF8F2;
      border-color: var(--ft-slate);
    }}
    .nav-controls {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }}
    .search-input, .sort-select {{
      font-family: var(--font-sans);
      font-size: 13px;
      padding: 6px 10px;
      border: 1px solid var(--ft-rule);
      background: var(--ft-paper-light);
      color: var(--ft-ink);
    }}
    .search-input {{ width: 220px; }}

    /* Main Container */
    .container {{
      max-width: 1380px;
      margin: 0 auto;
      padding: 22px 20px 60px;
    }}

    /* Editor's Note Box */
    .editorial-box {{
      background: var(--ft-paper-light);
      border: 1px solid var(--ft-rule);
      border-left: 5px solid var(--ft-claret);
      padding: 20px 24px;
      margin-bottom: 28px;
    }}
    .editorial-header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      gap: 8px;
      margin-bottom: 10px;
    }}
    .editorial-label {{
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: var(--ft-claret);
    }}
    .editorial-text {{
      font-size: 15.5px;
      color: var(--ft-ink);
      line-height: 1.78;
      margin-bottom: 12px;
    }}
    .coordination-note {{
      font-family: var(--font-sans);
      font-size: 12.5px;
      color: var(--ft-muted);
      background: var(--ft-wheat);
      padding: 8px 12px;
      margin-bottom: 12px;
    }}
    .theme-pills {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 7px;
      font-family: var(--font-sans);
    }}
    .theme-pill {{
      font-size: 12px;
      font-weight: 600;
      padding: 4px 10px;
      border: 1px solid var(--ft-rule-dark);
      background: transparent;
      color: var(--ft-ink);
      cursor: pointer;
    }}
    .theme-pill.active, .theme-pill:hover {{
      background: var(--ft-claret);
      border-color: var(--ft-claret);
      color: #FFF8F2;
    }}

    /* Front Page Layout */
    .front-page {{
      display: grid;
      grid-template-columns: 1.35fr 1fr;
      gap: 24px;
      padding-bottom: 30px;
      margin-bottom: 34px;
      border-bottom: 3px double var(--ft-rule-dark);
    }}
    @media (max-width: 980px) {{
      .front-page {{ grid-template-columns: 1fr; }}
    }}

    .lead-card {{
      background: var(--ft-paper-light);
      border: 1px solid var(--ft-rule);
      padding: 20px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .lead-badge {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.1em;
      text-transform: uppercase;
    }}
    .badge-pill {{
      padding: 3px 8px;
      color: #FFF8F2;
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 700;
      display: inline-block;
    }}
    .thumb-wrap {{
      position: relative;
      width: 100%;
      aspect-ratio: 16 / 9;
      overflow: hidden;
      background: #1A1816;
      border: 1px solid var(--ft-rule);
    }}
    .thumb-wrap img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
      transition: transform 0.25s ease;
    }}
    .thumb-wrap:hover img {{ transform: scale(1.03); }}
    .duration-tag {{
      position: absolute;
      right: 8px;
      bottom: 8px;
      background: rgba(26, 24, 22, 0.88);
      color: #FFF8F2;
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 600;
      padding: 2px 7px;
    }}
    .lead-headline {{
      font-family: var(--font-serif);
      font-size: clamp(22px, 2.5vw, 30px);
      font-weight: 900;
      line-height: 1.3;
      color: var(--ft-ink);
    }}
    .lead-headline:hover {{ color: var(--ft-claret); }}
    .subheadline {{
      font-size: 15px;
      font-weight: 600;
      color: var(--ft-muted);
      line-height: 1.5;
    }}
    .meta-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      font-family: var(--font-sans);
      font-size: 12px;
      color: var(--ft-muted);
      padding-bottom: 8px;
      border-bottom: 1px solid var(--ft-wheat-dark);
    }}
    .score-chip {{
      background: var(--ft-wheat);
      color: var(--ft-ink);
      font-weight: 700;
      padding: 2px 7px;
      border: 1px solid var(--ft-rule);
    }}
    .summary-text {{
      font-size: 14.5px;
      line-height: 1.72;
      color: var(--ft-body);
    }}
    .takeaway-box {{
      background: var(--ft-wheat);
      border-left: 3px solid var(--ft-oxford);
      padding: 9px 12px;
      font-family: var(--font-sans);
      font-size: 13px;
      color: var(--ft-ink);
    }}
    .editor-callout {{
      background: var(--ft-claret-soft);
      border-left: 3px solid var(--ft-claret);
      padding: 8px 12px;
      font-family: var(--font-sans);
      font-size: 12.5px;
      color: #4A0D22;
    }}
    .agent-reason {{
      font-family: var(--font-sans);
      font-size: 12px;
      color: var(--ft-muted);
      padding-top: 6px;
      border-top: 1px dashed var(--ft-rule);
    }}

    /* Timestamp Topics */
    .topics-list {{
      list-style: none;
      display: flex;
      flex-direction: column;
      gap: 6px;
      margin-top: 4px;
    }}
    .topics-list li {{
      font-family: var(--font-sans);
      font-size: 13px;
      line-height: 1.5;
      display: flex;
      align-items: baseline;
      gap: 8px;
    }}
    .ts-link {{
      flex-shrink: 0;
      font-family: 'Consolas', monospace;
      font-size: 11.5px;
      font-weight: 700;
      color: var(--ft-oxford);
      background: var(--ft-oxford-soft);
      padding: 1px 6px;
      border: 1px solid rgba(13, 118, 128, 0.25);
    }}
    .ts-link:hover {{
      background: var(--ft-oxford);
      color: #FFF8F2;
    }}

    /* Front Page Highlights Column */
    .highlights-col {{
      display: flex;
      flex-direction: column;
      gap: 16px;
    }}
    .highlights-header {{
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--ft-ink);
      padding-bottom: 6px;
      border-bottom: 2px solid var(--ft-ink);
    }}
    .highlight-card {{
      background: var(--ft-paper-light);
      border: 1px solid var(--ft-rule);
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }}
    .highlight-top {{
      display: grid;
      grid-template-columns: 132px 1fr;
      gap: 12px;
      align-items: start;
    }}
    @media (max-width: 560px) {{
      .highlight-top {{ grid-template-columns: 1fr; }}
    }}
    .highlight-headline {{
      font-family: var(--font-serif);
      font-size: 17px;
      font-weight: 700;
      line-height: 1.35;
      color: var(--ft-ink);
    }}
    .highlight-headline:hover {{ color: var(--ft-claret); }}

    /* Newspaper Sections */
    .section-block {{
      margin-bottom: 42px;
    }}
    .section-header {{
      border-top: 4px solid var(--ft-claret);
      border-bottom: 1px solid var(--ft-rule-dark);
      padding: 12px 0 10px;
      margin-bottom: 14px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      gap: 10px;
    }}
    .section-title-group {{
      display: flex;
      align-items: baseline;
      gap: 12px;
      flex-wrap: wrap;
    }}
    .section-title {{
      font-family: var(--font-serif);
      font-size: 24px;
      font-weight: 900;
      color: var(--ft-ink);
    }}
    .section-title-en {{
      font-family: var(--font-display);
      font-size: 13px;
      font-weight: 700;
      letter-spacing: 0.12em;
      color: var(--ft-muted);
    }}
    .section-funnel {{
      font-family: var(--font-sans);
      font-size: 12px;
      color: var(--ft-muted);
    }}
    .desk-brief-box {{
      background: var(--ft-wheat);
      padding: 11px 16px;
      margin-bottom: 18px;
      font-family: var(--font-sans);
      font-size: 13.5px;
      color: var(--ft-ink);
      border-left: 4px solid var(--ft-slate);
    }}
    .articles-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 20px;
    }}
    @media (max-width: 860px) {{
      .articles-grid {{ grid-template-columns: 1fr; }}
    }}
    .article-card {{
      background: var(--ft-paper-light);
      border: 1px solid var(--ft-rule);
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}
    .article-headline {{
      font-family: var(--font-serif);
      font-size: 19px;
      font-weight: 700;
      line-height: 1.38;
      color: var(--ft-ink);
    }}
    .article-headline:hover {{ color: var(--ft-claret); }}
    .keywords-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-top: 2px;
    }}
    .kw-tag {{
      font-family: var(--font-sans);
      font-size: 11px;
      padding: 2px 8px;
      background: var(--ft-wheat);
      color: var(--ft-body);
      border: 1px solid var(--ft-wheat-dark);
    }}
    .reassigned-tag {{
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 600;
      padding: 2px 7px;
      background: #EFE3C8;
      color: #6B4D0F;
      border: 1px solid #D4B97B;
    }}

    /* Editorial Board Report */
    .board-section {{
      background: var(--ft-paper-light);
      border: 1px solid var(--ft-rule);
      border-top: 4px solid var(--ft-slate);
      padding: 22px 24px;
      margin-top: 24px;
    }}
    .board-table {{
      width: 100%;
      border-collapse: collapse;
      font-family: var(--font-sans);
      font-size: 13px;
      margin: 14px 0 22px;
    }}
    .board-table th, .board-table td {{
      padding: 9px 12px;
      border-bottom: 1px solid var(--ft-rule);
      text-align: left;
    }}
    .board-table th {{
      background: var(--ft-wheat);
      font-weight: 700;
      color: var(--ft-ink);
    }}
    .dropped-list {{
      display: flex;
      flex-direction: column;
      gap: 8px;
      font-family: var(--font-sans);
      font-size: 13px;
    }}
    .dropped-item {{
      padding: 10px 12px;
      background: var(--ft-paper);
      border: 1px solid var(--ft-rule);
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 8px;
    }}
    .drop-badge {{
      font-size: 11px;
      font-weight: 700;
      padding: 2px 7px;
      background: var(--ft-wheat-dark);
      color: var(--ft-ink);
      text-transform: uppercase;
    }}

    .empty-state {{
      padding: 32px;
      text-align: center;
      font-family: var(--font-sans);
      color: var(--ft-muted);
      background: var(--ft-paper-light);
      border: 1px dashed var(--ft-rule);
    }}

    footer {{
      max-width: 1380px;
      margin: 0 auto;
      padding: 18px 20px 40px;
      border-top: 1px solid var(--ft-rule);
      font-family: var(--font-sans);
      font-size: 12px;
      color: var(--ft-muted);
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 8px;
    }}
    html[data-theme="ft"] {{
      --font-display: 'Cormorant Garamond', 'Gowun Batang', Georgia, 'Times New Roman', serif;
      --font-serif: Georgia, 'Gowun Batang', 'Times New Roman', serif;
      --font-sans: 'DM Sans', 'Noto Sans KR', -apple-system, sans-serif;
    }}

    html[data-theme="wsj"] {{
      --ft-paper: #FFFFFF;
      --ft-paper-light: #FFFFFF;
      --ft-wheat: #F4F4F4;
      --ft-wheat-dark: #E6E6E6;
      --ft-ink: #111111;
      --ft-body: #222222;
      --ft-muted: #555555;
      --ft-rule: #D6D6D6;
      --ft-rule-dark: #111111;
      --ft-claret: #C00000;
      --ft-claret-soft: #F7EFEF;
      --ft-oxford: #111111;
      --ft-oxford-soft: #F4F4F4;
      --ft-slate: #111111;
      --ft-gold: #555555;
      --font-display: 'Playfair', 'Noto Serif KR', Georgia, 'Times New Roman', serif;
      --font-serif: 'Newsreader', 'Noto Serif KR', Georgia, serif;
      --font-sans: 'Barlow Condensed', 'Gothic A1', sans-serif;
    }}

    html[data-theme="wsj"] body {{ line-height: 1.56; }}
    html[data-theme="wsj"] .edition-switcher {{ background-color: #111111; border-bottom-color: #333333; }}
    html[data-theme="wsj"] .edition-switcher-link.active {{ color: #FFFFFF; border-bottom-color: #C00000; background-color: rgba(192, 0, 0, 0.18); }}
    html[data-theme="wsj"] .top-bar {{ background-color: #F4F4F4; color: #111111; border-bottom: 1.5px solid #111111; font-variant-numeric: tabular-nums; letter-spacing: 0.04em; }}
    html[data-theme="wsj"] .pipeline-pill {{ background: #EAEAEA !important; color: #111111 !important; border: 1px solid #D6D6D6; border-radius: 0 !important; }}
    html[data-theme="wsj"] .pipeline-pill strong {{ color: #C00000 !important; }}
    html[data-theme="wsj"] .masthead {{ border-top: 2px solid #111111; border-bottom: 3px double #111111; padding-top: 16px; }}
    html[data-theme="wsj"] .masthead-title {{ font-family: 'Playfair', 'Noto Serif KR', Georgia, serif; font-variation-settings: 'wdth' 87.5, 'opsz' 72; font-weight: 900; letter-spacing: 0.05em; transform: scaleY(1.08); display: inline-block; }}
    html[data-theme="wsj"] .desk-nav,
    html[data-theme="wsj"] .section-nav,
    html[data-theme="wsj"] .sticky-nav {{ background: rgba(255, 255, 255, 0.98) !important; border-color: #D6D6D6; }}
    html[data-theme="wsj"] .article-card,
    html[data-theme="wsj"] .highlight-card,
    html[data-theme="wsj"] .lead-card {{ background: #FFFFFF !important; border: none !important; border-top: 1.5px solid #111111 !important; border-bottom: 1px solid #D6D6D6 !important; border-right: 1px solid #D6D6D6 !important; border-radius: 0 !important; }}
    html[data-theme="wsj"] .editors-note,
    html[data-theme="wsj"] .desk-brief {{ background: #F4F4F4 !important; border: 1px solid #D6D6D6 !important; border-top: 2px solid #C00000 !important; border-left: 1px solid #D6D6D6 !important; border-radius: 0 !important; }}
    html[data-theme="wsj"] .takeaway-box,
    html[data-theme="wsj"] .editor-comment {{ background: #F4F4F4 !important; color: #111111 !important; border-left: 2px solid #C00000 !important; border-radius: 0 !important; }}
    html[data-theme="wsj"] .tier-badge,
    html[data-theme="wsj"] .authority-badge {{ background: transparent !important; color: #111111 !important; border: 1px solid #111111 !important; border-radius: 0 !important; }}
    html[data-theme="wsj"] .theme-label.active {{ color: #FF6B6B; }}
    html[data-theme="wsj"] .switch-track input:checked + .switch-thumb {{ background-color: #C00000; }}

    .theme-switch {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      background: rgba(255, 255, 255, 0.08);
      border: 1px solid rgba(255, 255, 255, 0.22);
      padding: 3px 10px;
      border-radius: 999px;
      font-family: var(--font-sans);
      font-size: 11px;
      user-select: none;
    }}
    .theme-label {{ font-weight: 700; letter-spacing: 0.5px; color: #9EA3AE; cursor: pointer; transition: color 0.2s ease; }}
    .theme-label.active {{ color: #FFF1E5; }}
    html[data-theme="wsj"] .theme-label.active {{ color: #66C2FF; }}
    .switch-track {{ position: relative; display: inline-block; width: 34px; height: 18px; cursor: pointer; }}
    .switch-track input {{ opacity: 0; width: 0; height: 0; }}
    .switch-thumb {{ position: absolute; inset: 0; background-color: #990F3D; border-radius: 999px; transition: background-color 0.2s ease; }}
    .switch-thumb::before {{ content: ""; position: absolute; width: 12px; height: 12px; left: 3px; top: 3px; background-color: #FFF1E5; border-radius: 50%; transition: transform 0.2s ease; }}
    .switch-track input:checked + .switch-thumb {{ background-color: #0274B6; }}
    .switch-track input:checked + .switch-thumb::before {{ transform: translateX(16px); background-color: #FFFFFF; }}
    .font-scale-ctrl {{
      display: inline-flex;
      align-items: center;
      gap: 2px;
      background: rgba(255, 255, 255, 0.72);
      border: 1px solid #CCC1B7;
      padding: 2px;
      border-radius: 999px;
      font-family: 'Noto Sans KR', sans-serif;
      font-size: 11px;
      user-select: none;
    }}
    html[data-theme="wsj"] .font-scale-ctrl,
    html[data-theme="wsj"] .fs-btn {{ border-radius: 0; border-color: #D6D6D6; }}
    .fs-btn {{
      appearance: none;
      border: none;
      background: transparent;
      color: #1A1A1A;
      font-family: inherit;
      font-size: 13px;
      font-weight: 700;
      width: 22px;
      height: 20px;
      line-height: 1;
      border-radius: 999px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
    }}
    .fs-btn:hover:not(:disabled) {{ background: #990F3D; color: #FFFFFF; }}
    html[data-theme="wsj"] .fs-btn:hover:not(:disabled) {{ background: #111111; color: #FFFFFF; }}
    .fs-btn:disabled {{ opacity: 0.35; cursor: not-allowed; }}
    .fs-val {{
      min-width: 36px;
      text-align: center;
      font-size: 11px;
      font-weight: 700;
      font-variant-numeric: tabular-nums;
      color: #33302E;
      cursor: pointer;
      padding: 0 2px;
    }}
    @media print {{ .font-scale-ctrl {{ display: none !important; }} }}
  </style>
</head>
<body>
  <nav class="edition-switcher" aria-label="에디션 전환">
    <div class="edition-switcher-inner">
      <div class="edition-switcher-left">
        <span class="edition-switcher-brand">YouTube Curation Portal</span>
      </div>
      <div class="edition-switcher-right">
        <div class="edition-switcher-nav">
          <a class="edition-switcher-link" href="index.html">허브 홈</a>
          <a class="edition-switcher-link" href="weekly-youtube-curation.html">경제 · 지정학 채널 브리프</a>
          <a class="edition-switcher-link active" href="weekly_youtube_curation_agent.html" aria-current="page">경제 · 지정학 · AI 산업 큐레이션 브리프</a>
          <a class="edition-switcher-link" href="weekly_ai_tech_brief.html">AI 기술 큐레이션 브리프</a>
        </div>
        <div class="font-scale-ctrl" role="group" aria-label="글자 크기 조절">
          <button type="button" class="fs-btn" id="fs-dec" title="글자 작게" aria-label="글자 작게">−</button>
          <span class="fs-val" id="fs-val" title="클릭하여 100% 기본 크기로 복원">100%</span>
          <button type="button" class="fs-btn" id="fs-inc" title="글자 크게" aria-label="글자 크게">+</button>
        </div>
        <div class="theme-switch" role="group" aria-label="디자인 테마 전환 (FT / WSJ)">
          <span class="theme-label active" id="label-ft">FT</span>
          <label class="switch-track" title="Financial Times ↔ Wall Street Journal 디자인 전환">
            <input type="checkbox" id="theme-toggle" />
            <span class="switch-thumb"></span>
          </label>
          <span class="theme-label" id="label-wsj">WSJ</span>
        </div>
      </div>
    </div>
  </nav>
  <div class="top-bar">
    <div class="top-bar-inner">
      <div>MULTI-AGENT NEWSROOM EDITION · ISSUE #{iso_week} · {date_range_str}</div>
      <div class="pipeline-pill">
        <span>후보 탐색 <strong>{total_discovered}</strong></span>
        <span>→</span>
        <span>{section_count}개 데스크 선별 <strong>{total_submitted}</strong></span>
        <span>→</span>
        <span>편집장 최종 채택 <strong>{total_approved}</strong></span>
      </div>
    </div>
  </div>

  <header class="masthead">
    <div class="masthead-kicker">AI MULTI-AGENT CURATED WEEKLY NEWSPAPER</div>
    <h1 class="masthead-title" id="pub-title"></h1>
    <p class="masthead-sub" id="pub-sub"></p>
    <div class="edition-banner" id="edition-headline"></div>
    <div class="masthead-meta">
      <span>수집 기간: {date_range_str} (최근 {edition.days}일)</span>
      <span>편집국 구성: {section_names_joined} + 편집장 에이전트</span>
      <span>생성 시각: {generated_str}</span>
    </div>
  </header>

  <nav class="nav-wrap">
    <div class="nav-inner">
      <div class="nav-tabs" id="nav-tabs"></div>
      <div class="nav-controls">
        <input id="search-input" class="search-input" type="search" placeholder="기사·채널·키워드 검색..." />
        <select id="sort-select" class="sort-select">
          <option value="rank">편집장 순위순</option>
          <option value="editor_score">편집장 평점순</option>
          <option value="views">조회수순</option>
          <option value="newest">최신순</option>
        </select>
      </div>
    </div>
  </nav>

  <main class="container" id="app-root"></main>

  <footer>
    <span>THE WEEKLY EDITORIAL BRIEFING — Multi-Agent Newsroom System</span>
    <span>{section_count} Section Reporter Agents + 1 Editor-in-Chief Agent · Generated {generated_str}</span>
  </footer>

  <script id="edition-data" type="application/json">{edition_json}</script>
  <script>
    const EDITION = JSON.parse(document.getElementById('edition-data').textContent);

    const state = {{
      activeTab: 'all',
      search: '',
      theme: null,
      sort: 'rank',
    }};

    const DROP_LABELS = {{
      unverified_source: '비권위·듣보잡 탈락',
      duplicate: '중복 통합',
      overlap: '주제 겹침',
      lower_impact: '영향력 조정',
      off_topic: '주제 부적합',
      quota: '지면 정원',
    }};

    function esc(str) {{
      if (str == null) return '';
      return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }}

    function matchesFilters(art) {{
      if (state.theme) {{
        const inCross = (art.cross_themes || []).includes(state.theme);
        const inKw = (art.keywords || []).includes(state.theme);
        if (!inCross && !inKw) return false;
      }}
      if (state.search.trim()) {{
        const q = state.search.trim().toLowerCase();
        const hay = [
          art.headline,
          art.subheadline,
          art.executive_summary,
          art.channel_name,
          art.section_name,
          art.editor_note,
          ...(art.keywords || []),
          ...(art.cross_themes || []),
        ].join(' ').toLowerCase();
        if (!hay.includes(q)) return false;
      }}
      return true;
    }}

    function sortArticles(list) {{
      const copy = [...list];
      if (state.sort === 'editor_score') {{
        copy.sort((a, b) => b.editor_score - a.editor_score || b.view_count - a.view_count);
      }} else if (state.sort === 'views') {{
        copy.sort((a, b) => b.view_count - a.view_count);
      }} else if (state.sort === 'newest') {{
        copy.sort((a, b) => b.published_iso.localeCompare(a.published_iso));
      }} else {{
        copy.sort((a, b) => a.section_rank - b.section_rank || b.editor_score - a.editor_score);
      }}
      return copy;
    }}

    function renderTopics(topics) {{
      if (!topics || !topics.length) return '';
      return `<ul class="topics-list">${{
        topics.map(t => `
          <li>
            <a class="ts-link" href="${{esc(t.url)}}" target="_blank" rel="noopener">[${{esc(t.timestamp)}}]</a>
            <span>${{esc(t.topic)}}</span>
          </li>
        `).join('')
      }}</ul>`;
    }}

    function renderPlacementBadge(art) {{
      if (art.placement === 'lead') {{
        return `<span class="badge-pill" style="background:#990F3D;">1면 톱기사</span>`;
      }}
      if (art.placement === 'front_highlight') {{
        return `<span class="badge-pill" style="background:#262A33;">1면 주요기사</span>`;
      }}
      return `<span class="badge-pill" style="background:${{esc(art.accent_color)}};">#${{art.section_rank}}</span>`;
    }}

    function renderLeadCard(art) {{
      if (!art) return '';
      return `
        <article class="lead-card">
          <div class="lead-badge">
            <span class="badge-pill" style="background:#990F3D;">FRONT PAGE LEAD STORY</span>
            <span class="badge-pill" style="background:${{esc(art.accent_color)}};">${{esc(art.section_name)}}</span>
            ${{art.reassigned_from ? `<span class="reassigned-tag">편집장 재배치 (원 제출: ${{esc(art.reassigned_from)}})</span>` : ''}}
          </div>
          <a class="thumb-wrap" href="${{esc(art.url)}}" target="_blank" rel="noopener">
            <img src="${{esc(art.thumbnail)}}" alt="${{esc(art.headline)}}" loading="lazy" />
            ${{art.duration_label ? `<span class="duration-tag">${{esc(art.duration_label)}}</span>` : ''}}
          </a>
          <a href="${{esc(art.url)}}" target="_blank" rel="noopener">
            <h2 class="lead-headline">${{esc(art.headline)}}</h2>
          </a>
          <p class="subheadline">${{esc(art.subheadline)}}</p>
          <div class="meta-row">
            <strong>${{esc(art.speaker_or_institution)}}</strong>
            <span class="score-chip" style="background:#262A33; color:#FFF8F2; border-color:#262A33;">Tier ${{esc(art.authority_tier)}}</span>
            <span>· ${{esc(art.channel_name)}}</span>
            <span>· ${{esc(art.published_date)}}</span>
            <span class="score-chip">편집장 ${{art.editor_score}}점 / 기자 ${{art.impact_score}}점</span>
          </div>
          <p class="summary-text">${{esc(art.executive_summary)}}</p>
          ${{art.key_takeaway ? `<div class="takeaway-box"><strong>핵심 시사점:</strong> ${{esc(art.key_takeaway)}}</div>` : ''}}
          ${{art.editor_note ? `<div class="editor-callout"><strong>편집장 한줄평:</strong> ${{esc(art.editor_note)}}</div>` : ''}}
          ${{renderTopics(art.key_topics)}}
          ${{art.selection_reason ? `<div class="agent-reason"><strong>${{esc(art.agent_name)}} 선별 사유:</strong> ${{esc(art.selection_reason)}}</div>` : ''}}
        </article>
      `;
    }}

    function renderHighlightCard(art) {{
      return `
        <article class="highlight-card">
          <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
            <span class="badge-pill" style="background:${{esc(art.accent_color)}};">${{esc(art.section_name)}}</span>
            <span class="score-chip" style="font-size:11px;">편집장 ${{art.editor_score}}점</span>
            <span style="font-family:var(--font-sans); font-size:11.5px; color:var(--ft-muted);">${{esc(art.channel_name)}} · ${{esc(art.view_label)}}</span>
          </div>
          <div class="highlight-top">
            <a class="thumb-wrap" href="${{esc(art.url)}}" target="_blank" rel="noopener">
              <img src="${{esc(art.thumbnail)}}" alt="${{esc(art.headline)}}" loading="lazy" />
              ${{art.duration_label ? `<span class="duration-tag">${{esc(art.duration_label)}}</span>` : ''}}
            </a>
            <div>
              <a href="${{esc(art.url)}}" target="_blank" rel="noopener">
                <h3 class="highlight-headline">${{esc(art.headline)}}</h3>
              </a>
              <p class="summary-text" style="font-size:13.5px; margin-top:5px;">${{esc(art.executive_summary)}}</p>
            </div>
          </div>
          ${{art.editor_note ? `<div class="editor-callout" style="font-size:12px;"><strong>편집장:</strong> ${{esc(art.editor_note)}}</div>` : ''}}
          ${{renderTopics((art.key_topics || []).slice(0, 3))}}
        </article>
      `;
    }}

    function renderArticleCard(art) {{
      return `
        <article class="article-card">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
            <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
              ${{renderPlacementBadge(art)}}
              <span class="score-chip" style="font-size:11.5px;">편집장 ${{art.editor_score}}점 · 기자 ${{art.impact_score}}점</span>
              ${{art.reassigned_from ? `<span class="reassigned-tag">재배치 ← ${{esc(art.reassigned_from)}}</span>` : ''}}
            </div>
            <span style="font-family:var(--font-sans); font-size:12px; color:var(--ft-muted);">${{esc(art.published_date)}}</span>
          </div>
          <a class="thumb-wrap" href="${{esc(art.url)}}" target="_blank" rel="noopener">
            <img src="${{esc(art.thumbnail)}}" alt="${{esc(art.headline)}}" loading="lazy" />
            ${{art.duration_label ? `<span class="duration-tag">${{esc(art.duration_label)}}</span>` : ''}}
          </a>
          <a href="${{esc(art.url)}}" target="_blank" rel="noopener">
            <h3 class="article-headline">${{esc(art.headline)}}</h3>
          </a>
          <p class="subheadline" style="font-size:14px;">${{esc(art.subheadline)}}</p>
          <div class="meta-row">
            <strong>${{esc(art.speaker_or_institution)}}</strong>
            <span class="score-chip" style="background:#262A33; color:#FFF8F2; border-color:#262A33;">Tier ${{esc(art.authority_tier)}}</span>
            <span>· ${{esc(art.channel_name)}}</span>
            <span>· ${{esc(art.authority_match || (art.authority_type === 'authority_channel' ? '권위 채널' : '권위 연사 출연'))}}</span>
          </div>
          <p class="summary-text">${{esc(art.executive_summary)}}</p>
          ${{art.key_takeaway ? `<div class="takeaway-box"><strong>핵심 시사점:</strong> ${{esc(art.key_takeaway)}}</div>` : ''}}
          ${{art.editor_note ? `<div class="editor-callout"><strong>편집장 한줄평:</strong> ${{esc(art.editor_note)}}</div>` : ''}}
          ${{renderTopics(art.key_topics)}}
          <div class="keywords-row">
            ${{(art.cross_themes || []).map(t => `<span class="kw-tag" style="background:var(--ft-claret-soft); border-color:#DFB3C1;">#${{esc(t)}}</span>`).join('')}}
            ${{(art.keywords || []).map(k => `<span class="kw-tag">${{esc(k)}}</span>`).join('')}}
          </div>
          ${{art.selection_reason ? `<div class="agent-reason"><strong>데스크 선별 사유:</strong> ${{esc(art.selection_reason)}}</div>` : ''}}
        </article>
      `;
    }}

    function renderEditorialBox() {{
      const themesHtml = (EDITION.cross_section_themes || []).map(t => `
        <button class="theme-pill ${{state.theme === t ? 'active' : ''}}" data-theme="${{esc(t)}}">#${{esc(t)}}</button>
      `).join('');
      return `
        <section class="editorial-box">
          <div class="editorial-header">
            <span class="editorial-label">EDITOR-IN-CHIEF'S WEEKLY NOTE · 편집장의 말</span>
            <span style="font-family:var(--font-sans); font-size:12px; color:var(--ft-muted);">${{(EDITION.sections || []).length}}개 섹션 데스크 통합 사설</span>
          </div>
          <p class="editorial-text">${{esc(EDITION.editors_note)}}</p>
          ${{EDITION.coordination_summary ? `<div class="coordination-note"><strong>편집회의 조율 요약:</strong> ${{esc(EDITION.coordination_summary)}}</div>` : ''}}
          <div class="theme-pills">
            <span style="font-size:12px; font-weight:700; color:var(--ft-muted); margin-right:4px;">교차 테마 필터:</span>
            <button class="theme-pill ${{state.theme === null ? 'active' : ''}}" data-theme="">전체 보기</button>
            ${{themesHtml}}
          </div>
        </section>
      `;
    }}

    function renderBoardReport() {{
      const rows = (EDITION.sections || []).map(sec => `
        <tr>
          <td><strong style="color:${{esc(sec.accent_color)}};">${{esc(sec.section_name)}}</strong></td>
          <td>${{esc(sec.agent_name)}}</td>
          <td>${{sec.candidates_discovered}}개</td>
          <td>${{sec.candidates_selected}}개</td>
          <td><strong>${{sec.final_approved}}개</strong></td>
          <td>${{esc(sec.desk_brief)}}</td>
        </tr>
      `).join('');

      const droppedHtml = (EDITION.dropped_articles || []).length
        ? EDITION.dropped_articles.map(d => `
            <div class="dropped-item">
              <div>
                <span class="drop-badge">${{esc(DROP_LABELS[d.drop_category] || d.drop_category)}}</span>
                <strong style="margin-left:6px;">${{esc(d.headline)}}</strong>
                <span style="color:var(--ft-muted); margin-left:6px;">(${{esc(d.channel_name)}} · 원 제출: ${{esc(d.submitted_section_name)}})</span>
              </div>
              <div style="color:var(--ft-muted);">${{esc(d.reason)}}</div>
            </div>
          `).join('')
        : `<div class="empty-state">이번 호에서는 보류/중복 탈락된 기사가 없습니다.</div>`;

      return `
        <section class="board-section">
          <div class="editorial-label" style="color:var(--ft-slate);">EDITORIAL BOARD TRANSPARENCY REPORT</div>
          <h2 class="section-title" style="margin-top:4px;">편집회의 조율 및 선별 리포트</h2>
          <p style="font-family:var(--font-sans); font-size:13.5px; color:var(--ft-muted); margin-top:4px;">
            각 도메인 에이전트가 유튜브에서 탐색·선별한 후보들이 신문 편집장 에이전트의 최종 조율을 거쳐 지면에 배치된 과정입니다.
          </p>
          <table class="board-table">
            <thead>
              <tr>
                <th>섹션</th>
                <th>담당 에이전트</th>
                <th>유튜브 후보 탐색</th>
                <th>에이전트 선별 제출</th>
                <th>편집장 최종 채택</th>
                <th>데스크 주간 동향</th>
              </tr>
            </thead>
            <tbody>${{rows}}</tbody>
          </table>
          <h3 style="font-family:var(--font-serif); font-size:18px; margin-bottom:10px;">보류 · 중복 조율 기사 내역 (${{(EDITION.dropped_articles || []).length}}건)</h3>
          <div class="dropped-list">${{droppedHtml}}</div>
        </section>
      `;
    }}

    function renderNavTabs() {{
      const tabs = [
        {{ id: 'all', label: `전체 신문 (${{EDITION.stats.total_approved}})` }},
        ...(EDITION.sections || []).map(s => ({{
          id: s.section_id,
          label: `${{s.section_name}} (${{s.final_approved}})`,
        }})),
        {{ id: 'board', label: `편집회의 리포트` }},
      ];
      const wrap = document.getElementById('nav-tabs');
      wrap.innerHTML = tabs.map(t => `
        <button class="nav-tab ${{state.activeTab === t.id ? 'active' : ''}}" data-tab="${{esc(t.id)}}">${{esc(t.label)}}</button>
      `).join('');
      wrap.querySelectorAll('.nav-tab').forEach(btn => {{
        btn.addEventListener('click', () => {{
          state.activeTab = btn.dataset.tab;
          render();
          window.scrollTo({{ top: 0, behavior: 'smooth' }});
        }});
      }});
    }}

    function render() {{
      renderNavTabs();
      const root = document.getElementById('app-root');

      if (state.activeTab === 'board') {{
        root.innerHTML = renderEditorialBox() + renderBoardReport();
        bindThemeButtons();
        return;
      }}

      let html = renderEditorialBox();

      const hasFilter = Boolean(state.search.trim() || state.theme);
      if (state.activeTab === 'all' && !hasFilter && EDITION.lead_article) {{
        html += `
          <section class="front-page">
            <div>${{renderLeadCard(EDITION.lead_article)}}</div>
            <div class="highlights-col">
              <div class="highlights-header">FRONT PAGE HIGHLIGHTS · 이번 주 1면 주요기사</div>
              ${{(EDITION.front_highlights || []).map(renderHighlightCard).join('')}}
            </div>
          </section>
        `;
      }}

      const targetSections = state.activeTab === 'all'
        ? (EDITION.sections || [])
        : (EDITION.sections || []).filter(s => s.section_id === state.activeTab);

      let renderedCount = 0;
      for (const sec of targetSections) {{
        const filtered = sortArticles((sec.articles || []).filter(matchesFilters));
        if (hasFilter && filtered.length === 0) continue;
        renderedCount += filtered.length;

        html += `
          <section class="section-block" id="sec-${{esc(sec.section_id)}}">
            <div class="section-header" style="border-top-color:${{esc(sec.accent_color)}};">
              <div class="section-title-group">
                <h2 class="section-title">${{esc(sec.section_name)}}</h2>
                <span class="section-title-en">${{esc(sec.section_name_en)}}</span>
              </div>
              <div class="section-funnel">
                ${{esc(sec.agent_name)}} · 후보 ${{sec.candidates_discovered}} → 제출 ${{sec.candidates_selected}} → 최종 <strong>${{sec.final_approved}}</strong>건
              </div>
            </div>
            <div class="desk-brief-box" style="border-left-color:${{esc(sec.accent_color)}};">
              <strong>데스크 브리프:</strong> ${{esc(sec.desk_brief)}}
            </div>
            ${{filtered.length
              ? `<div class="articles-grid">${{filtered.map(renderArticleCard).join('')}}</div>`
              : `<div class="empty-state">조건에 해당하는 기사가 없습니다.</div>`
            }}
          </section>
        `;
      }}

      if (hasFilter && renderedCount === 0) {{
        html += `<div class="empty-state">검색어 또는 교차 테마 조건에 맞는 기사가 없습니다.</div>`;
      }}

      if (state.activeTab === 'all' && !hasFilter) {{
        html += renderBoardReport();
      }}

      root.innerHTML = html;
      bindThemeButtons();
    }}

    function bindThemeButtons() {{
      document.querySelectorAll('.theme-pill').forEach(btn => {{
        btn.addEventListener('click', () => {{
          const val = btn.dataset.theme;
          state.theme = val ? (state.theme === val ? null : val) : null;
          render();
        }});
      }});
    }}

    document.getElementById('pub-title').textContent = EDITION.publication_title;
    document.getElementById('pub-sub').textContent = EDITION.publication_subtitle;
    document.getElementById('edition-headline').textContent = EDITION.edition_headline;

    document.getElementById('search-input').addEventListener('input', e => {{
      state.search = e.target.value;
      render();
    }});
    document.getElementById('sort-select').addEventListener('change', e => {{
      state.sort = e.target.value;
      render();
    }});

    render();
  </script>
  <script>
    (function () {{
      var htmlEl = document.documentElement;
      var toggle = document.getElementById('theme-toggle');
      var labelFt = document.getElementById('label-ft');
      var labelWsj = document.getElementById('label-wsj');
      function syncLinks(mode) {{
        document.querySelectorAll('.edition-switcher-link').forEach(function (a) {{
          var base = a.getAttribute('href').split('?')[0];
          a.setAttribute('href', base + '?theme=' + mode);
        }});
      }}
      function applyTheme(t) {{
        var mode = t === 'wsj' ? 'wsj' : 'ft';
        htmlEl.setAttribute('data-theme', mode);
        if (toggle) toggle.checked = (mode === 'wsj');
        if (labelFt) labelFt.classList.toggle('active', mode === 'ft');
        if (labelWsj) labelWsj.classList.toggle('active', mode === 'wsj');
        syncLinks(mode);
        try {{ localStorage.setItem('yc_theme', mode); }} catch (e) {{}}
      }}
      var urlTheme = new URLSearchParams(window.location.search).get('theme');
      applyTheme(urlTheme || htmlEl.getAttribute('data-theme') || 'ft');
      if (toggle) toggle.addEventListener('change', function () {{ applyTheme(toggle.checked ? 'wsj' : 'ft'); }});
      if (labelFt) labelFt.addEventListener('click', function () {{ applyTheme('ft'); }});
      if (labelWsj) labelWsj.addEventListener('click', function () {{ applyTheme('wsj'); }});

      var fsDec = document.getElementById('fs-dec');
      var fsInc = document.getElementById('fs-inc');
      var fsVal = document.getElementById('fs-val');
      var fsTargets = document.querySelectorAll('body > :not(.edition-switcher):not(.top-bar):not(script)');
      var FS_MIN = 80, FS_MAX = 150, FS_STEP = 10, currentFs = 100;
      try {{
        var savedFs = parseInt(localStorage.getItem('yc_font_scale') || '100', 10);
        if (!isNaN(savedFs) && savedFs >= FS_MIN && savedFs <= FS_MAX) currentFs = savedFs;
      }} catch (e) {{}}
      function applyFontScale(pct) {{
        currentFs = Math.max(FS_MIN, Math.min(FS_MAX, Math.round(pct / FS_STEP) * FS_STEP));
        var z = (currentFs / 100).toFixed(2);
        fsTargets.forEach(function (el) {{ el.style.zoom = (currentFs === 100) ? '' : z; }});
        if (fsVal) fsVal.textContent = currentFs + '%';
        if (fsDec) fsDec.disabled = (currentFs <= FS_MIN);
        if (fsInc) fsInc.disabled = (currentFs >= FS_MAX);
        try {{ localStorage.setItem('yc_font_scale', String(currentFs)); }} catch (e) {{}}
      }}
      applyFontScale(currentFs);
      if (fsDec) fsDec.addEventListener('click', function () {{ applyFontScale(currentFs - FS_STEP); }});
      if (fsInc) fsInc.addEventListener('click', function () {{ applyFontScale(currentFs + FS_STEP); }});
      if (fsVal) fsVal.addEventListener('click', function () {{ applyFontScale(100); }});
    }})();
  </script>
</body>
</html>
"""


def write_editorial_newspaper_html(
    edition: EditorialEdition,
    output_path: str | Path,
) -> Path:
    """Render and write the multi-agent weekly editorial newspaper HTML file."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    html = render_editorial_newspaper_html(edition)
    path.write_text(html, encoding="utf-8")
    return path
