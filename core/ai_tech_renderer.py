"""Financial Times / WSJ Dual-Theme HTML Renderer for WEEKLY AI TECHNOLOGY BRIEF.

Two dedicated tabs:
1) AI 관련 영상 Tab (YouTube & X frontier speaker videos in AI EDITORIAL EDITION format)
2) AI 기술 논문 Tab (Weekly AI research papers summarized in <=1,000 Korean chars with keyword & category filtering)
"""

from __future__ import annotations

import json
from datetime import timedelta, timezone
from pathlib import Path

from core.ai_tech_models import AITechBriefEdition, AITechVideoArticle, CuratedPaper
from core.newspaper_summarizer import normalize_timestamp, timestamp_to_seconds

KST = timezone(timedelta(hours=9))


def _format_views_ko(views: int) -> str:
    if views <= 0:
        return ""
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


def _serialize_video(v: AITechVideoArticle) -> dict:
    pub_kst = v.published_at.astimezone(KST)
    topics_data = []
    for t in v.key_topics:
        sec = timestamp_to_seconds(t.timestamp)
        ts_label = normalize_timestamp(t.timestamp)
        ts_url = (
            f"https://www.youtube.com/watch?v={v.video_id}&t={sec}s"
            if v.platform == "youtube"
            else v.url
        )
        topics_data.append(
            {
                "timestamp": ts_label,
                "seconds": sec,
                "url": ts_url,
                "topic": t.topic,
            }
        )
    return {
        "video_id": v.video_id,
        "platform": v.platform,
        "channel_name": v.channel_name,
        "original_title": v.original_title,
        "url": v.url,
        "thumbnail": v.thumbnail,
        "published_iso": pub_kst.isoformat(),
        "published_date": pub_kst.strftime("%Y.%m.%d"),
        "duration_seconds": v.duration_seconds,
        "duration_label": _format_duration(v.duration_seconds),
        "view_count": v.view_count,
        "view_label": _format_views_ko(v.view_count),
        "authority_type": v.authority_type,
        "authority_match": v.authority_match,
        "speaker_or_institution": v.speaker_or_institution or v.channel_name,
        "authority_tier": v.authority_tier,
        "placement": v.placement,
        "rank": v.rank,
        "impact_score": v.impact_score,
        "editor_score": v.editor_score,
        "selection_reason": v.selection_reason,
        "editor_note": v.editor_note,
        "headline": v.headline,
        "subheadline": v.subheadline,
        "executive_summary": v.executive_summary,
        "key_takeaway": v.key_takeaway,
        "key_topics": topics_data,
        "keywords": v.keywords,
    }


def _serialize_paper(p: CuratedPaper) -> dict:
    pub_kst = p.published_at.astimezone(KST)
    return {
        "arxiv_id": p.arxiv_id,
        "title_ko": p.title_ko,
        "title_en": p.title_en,
        "authors_short": p.authors_short,
        "affiliation": p.affiliation,
        "category": p.category,
        "published_iso": pub_kst.isoformat(),
        "published_date": pub_kst.strftime("%Y.%m.%d"),
        "arxiv_url": p.arxiv_url,
        "pdf_url": p.pdf_url,
        "project_url": p.project_url,
        "github_url": p.github_url,
        "upvotes": p.upvotes,
        "github_stars": p.github_stars,
        "source": p.source,
        "impact_score": p.impact_score,
        "one_line_takeaway": p.one_line_takeaway,
        "summary_ko": p.summary_ko,
        "summary_char_count": len(p.summary_ko),
        "key_contributions": p.key_contributions,
        "keywords": p.keywords,
    }


def render_ai_tech_brief_html(edition: AITechBriefEdition) -> str:
    """Render standalone FT/WSJ-styled WEEKLY AI TECHNOLOGY BRIEF HTML page."""
    now_kst = edition.generated_at.astimezone(KST)
    start_kst = now_kst - timedelta(days=edition.days)
    _, iso_week, _ = now_kst.isocalendar()

    date_range_str = f"{start_kst.strftime('%Y년 %m월 %d일')} — {now_kst.strftime('%Y년 %m월 %d일')}"
    generated_str = now_kst.strftime("%Y.%m.%d %H:%M KST")

    total_videos_discovered = edition.videos_discovered + edition.x_videos_discovered
    total_videos_approved = len(edition.videos)
    total_papers_approved = len(edition.papers)

    payload = {
        "publication_title": edition.publication_title,
        "publication_subtitle": edition.publication_subtitle,
        "issue_number": iso_week,
        "date_range": date_range_str,
        "generated_at": generated_str,
        "days": edition.days,
        "edition_headline": edition.edition_headline,
        "editors_note": edition.editors_note,
        "video_desk_brief": edition.video_desk_brief,
        "paper_desk_brief": edition.paper_desk_brief,
        "cross_themes": edition.cross_themes,
        "stats": {
            "yt_discovered": edition.videos_discovered,
            "x_discovered": edition.x_videos_discovered,
            "videos_discovered": total_videos_discovered,
            "videos_approved": total_videos_approved,
            "papers_discovered": edition.papers_discovered,
            "papers_approved": total_papers_approved,
        },
        "lead_video": _serialize_video(edition.lead_video) if edition.lead_video else None,
        "front_highlights": [_serialize_video(v) for v in edition.front_highlights],
        "videos": [_serialize_video(v) for v in edition.videos],
        "papers": [_serialize_paper(p) for p in edition.papers],
    }

    edition_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="ko" data-theme="ft">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{edition.publication_title} — 주간 프론티어 AI 영상·논문 브리프</title>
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
      --font-display: 'Cormorant Garamond', 'Gowun Batang', Georgia, 'Times New Roman', serif;
      --font-serif: Georgia, 'Gowun Batang', 'Times New Roman', serif;
      --font-sans: 'DM Sans', 'Noto Sans KR', -apple-system, BlinkMacSystemFont, sans-serif;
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

    * {{ box-sizing: border-box; margin: 0; padding: 0; }}

    body {{
      background-color: var(--ft-paper);
      color: var(--ft-body);
      font-family: var(--font-serif);
      line-height: 1.65;
      -webkit-font-smoothing: antialiased;
    }}

    a {{ color: inherit; text-decoration: none; }}

    /* Shared Edition Switcher Bar */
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
    .edition-switcher-brand {{
      color: #CCC1B7;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      font-size: 11px;
      padding: 9px 0;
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

    /* Top Utility Bar */
    .top-bar {{
      background: var(--ft-slate);
      color: #F2DFCE;
      font-family: var(--font-sans);
      font-size: 12px;
      padding: 8px 20px;
      border-bottom: 2px solid var(--ft-oxford);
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
      flex-wrap: wrap;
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
      color: var(--ft-oxford);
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
      font-size: 13.5px;
      color: var(--ft-muted);
      margin-top: 8px;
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

    /* Sticky Tab Navigation + Controls */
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
      gap: 8px;
    }}
    .nav-tab {{
      font-family: var(--font-sans);
      font-size: 13.5px;
      font-weight: 700;
      padding: 8px 18px;
      border: 1px solid var(--ft-rule);
      background: var(--ft-paper-light);
      color: var(--ft-body);
      cursor: pointer;
      transition: all 0.15s ease;
    }}
    .nav-tab:hover {{ border-color: var(--ft-ink); }}
    .nav-tab.active {{
      background: var(--ft-oxford);
      color: #FFF8F2;
      border-color: var(--ft-oxford);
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
      padding: 7px 11px;
      border: 1px solid var(--ft-rule);
      background: var(--ft-paper-light);
      color: var(--ft-ink);
    }}
    .search-input {{ width: 250px; }}

    /* Main Container */
    .container {{
      max-width: 1380px;
      margin: 0 auto;
      padding: 22px 20px 60px;
    }}

    /* Editor's Note */
    .editorial-box {{
      background: var(--ft-paper-light);
      border: 1px solid var(--ft-rule);
      border-left: 5px solid var(--ft-oxford);
      padding: 18px 22px;
      margin-bottom: 24px;
    }}
    .editorial-header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      gap: 8px;
      margin-bottom: 8px;
    }}
    .editorial-label {{
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: var(--ft-oxford);
    }}
    .editorial-text {{
      font-size: 15px;
      color: var(--ft-ink);
      line-height: 1.76;
    }}

    /* Filter Bar (Platform, Category & Keyword Filter) */
    .filter-panel {{
      background: var(--ft-paper-light);
      border: 1px solid var(--ft-rule);
      padding: 14px 18px;
      margin-bottom: 22px;
      display: flex;
      flex-direction: column;
      gap: 11px;
      font-family: var(--font-sans);
    }}
    .filter-row {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 7px;
    }}
    .filter-label {{
      font-size: 12px;
      font-weight: 700;
      color: var(--ft-muted);
      margin-right: 4px;
      min-width: 78px;
    }}
    .filter-pill {{
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 600;
      padding: 4px 11px;
      border: 1px solid var(--ft-rule);
      background: var(--ft-paper);
      color: var(--ft-body);
      cursor: pointer;
      transition: all 0.14s ease;
    }}
    .filter-pill:hover {{ border-color: var(--ft-ink); color: var(--ft-ink); }}
    .filter-pill.active {{
      background: var(--ft-claret);
      border-color: var(--ft-claret);
      color: #FFF8F2;
    }}
    .filter-pill.cat-pill.active {{
      background: var(--ft-oxford);
      border-color: var(--ft-oxford);
      color: #FFF8F2;
    }}
    .filter-count {{
      opacity: 0.78;
      font-size: 11px;
      margin-left: 3px;
    }}
    .active-filter-banner {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 8px;
      padding: 8px 14px;
      background: var(--ft-oxford-soft);
      border: 1px solid rgba(13, 118, 128, 0.3);
      font-family: var(--font-sans);
      font-size: 12.5px;
      color: var(--ft-ink);
      margin-bottom: 18px;
    }}
    .reset-btn {{
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 700;
      padding: 3px 10px;
      border: 1px solid var(--ft-ink);
      background: transparent;
      color: var(--ft-ink);
      cursor: pointer;
    }}
    .reset-btn:hover {{ background: var(--ft-ink); color: #FFF8F2; }}

    /* Front Page Layout (Videos Tab) */
    .front-page {{
      display: grid;
      grid-template-columns: 1.35fr 1fr;
      gap: 24px;
      padding-bottom: 28px;
      margin-bottom: 30px;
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
      gap: 7px;
      flex-wrap: wrap;
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.08em;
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
    .platform-badge {{
      padding: 2px 8px;
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.04em;
      border: 1px solid var(--ft-rule-dark);
    }}
    .platform-badge.yt {{ background: #990F3D; color: #FFF8F2; border-color: #990F3D; }}
    .platform-badge.x {{ background: #1A1816; color: #FFFFFF; border-color: #1A1816; }}

    .thumb-wrap {{
      position: relative;
      width: 100%;
      aspect-ratio: 16 / 9;
      overflow: hidden;
      background: #1A1816;
      border: 1px solid var(--ft-rule);
      display: block;
    }}
    .thumb-wrap img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
      transition: transform 0.25s ease;
    }}
    .thumb-wrap:hover img {{ transform: scale(1.03); }}
    .x-poster {{
      width: 100%;
      height: 100%;
      background: linear-gradient(135deg, #1A1D24 0%, #262A33 100%);
      color: #FFF8F2;
      display: flex;
      flex-direction: column;
      justify-content: center;
      align-items: center;
      padding: 20px;
      text-align: center;
      font-family: var(--font-sans);
      gap: 8px;
    }}
    .x-poster-mark {{ font-size: 28px; font-weight: 900; letter-spacing: 0.08em; }}
    .x-poster-sub {{ font-size: 13px; color: #D8CFC7; max-width: 85%; }}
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
      gap: 8px;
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
      font-family: var(--font-sans);
      font-size: 11.5px;
    }}
    .summary-text {{
      font-size: 14.5px;
      line-height: 1.74;
      color: var(--ft-body);
    }}
    .takeaway-box {{
      background: var(--ft-wheat);
      border-left: 3px solid var(--ft-oxford);
      padding: 9px 12px;
      font-family: var(--font-sans);
      font-size: 13px;
      color: var(--ft-ink);
      line-height: 1.55;
    }}
    .editor-callout {{
      background: var(--ft-claret-soft);
      border-left: 3px solid var(--ft-claret);
      padding: 8px 12px;
      font-family: var(--font-sans);
      font-size: 12.5px;
      color: #4A0D22;
      line-height: 1.55;
    }}
    .agent-reason {{
      font-family: var(--font-sans);
      font-size: 12px;
      color: var(--ft-muted);
      padding-top: 6px;
      border-top: 1px dashed var(--ft-rule);
    }}

    /* Timestamps */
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
    .ts-link:hover {{ background: var(--ft-oxford); color: #FFF8F2; }}

    /* Front Page Highlights */
    .highlights-col {{ display: flex; flex-direction: column; gap: 16px; }}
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
    @media (max-width: 560px) {{ .highlight-top {{ grid-template-columns: 1fr; }} }}
    .highlight-headline {{
      font-family: var(--font-serif);
      font-size: 17px;
      font-weight: 700;
      line-height: 1.35;
      color: var(--ft-ink);
    }}
    .highlight-headline:hover {{ color: var(--ft-claret); }}

    /* Section Header & Grid */
    .section-header {{
      border-top: 4px solid var(--ft-oxford);
      border-bottom: 1px solid var(--ft-rule-dark);
      padding: 12px 0 10px;
      margin-bottom: 14px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      gap: 10px;
    }}
    .section-title-group {{ display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }}
    .section-title {{ font-family: var(--font-serif); font-size: 24px; font-weight: 900; color: var(--ft-ink); }}
    .section-title-en {{ font-family: var(--font-display); font-size: 13px; font-weight: 700; letter-spacing: 0.12em; color: var(--ft-muted); }}
    .section-funnel {{ font-family: var(--font-sans); font-size: 12px; color: var(--ft-muted); }}
    .desk-brief-box {{
      background: var(--ft-wheat);
      padding: 11px 16px;
      margin-bottom: 18px;
      font-family: var(--font-sans);
      font-size: 13.5px;
      color: var(--ft-ink);
      border-left: 4px solid var(--ft-oxford);
    }}
    .articles-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 20px;
    }}
    @media (max-width: 860px) {{ .articles-grid {{ grid-template-columns: 1fr; }} }}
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

    /* Paper Cards (Tab 2) */
    .papers-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 20px;
    }}
    @media (max-width: 900px) {{ .papers-grid {{ grid-template-columns: 1fr; }} }}
    .paper-card {{
      background: var(--ft-paper-light);
      border: 1px solid var(--ft-rule);
      border-top: 3px solid var(--ft-oxford);
      padding: 20px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}
    .paper-title-ko {{
      font-family: var(--font-serif);
      font-size: 19.5px;
      font-weight: 800;
      line-height: 1.36;
      color: var(--ft-ink);
    }}
    .paper-title-ko:hover {{ color: var(--ft-claret); }}
    .paper-title-en {{
      font-family: var(--font-sans);
      font-size: 12.5px;
      color: var(--ft-muted);
      line-height: 1.45;
      font-style: italic;
    }}
    .paper-summary {{
      font-size: 14.2px;
      line-height: 1.78;
      color: var(--ft-body);
      text-align: justify;
    }}
    .paper-contribs {{
      list-style: none;
      display: flex;
      flex-direction: column;
      gap: 5px;
      padding: 10px 12px;
      background: var(--ft-paper);
      border: 1px solid var(--ft-wheat-dark);
      font-family: var(--font-sans);
      font-size: 12.8px;
      color: var(--ft-body);
    }}
    .paper-contribs li::before {{
      content: "▪ ";
      color: var(--ft-oxford);
      font-weight: 700;
    }}
    .paper-links {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: auto;
      padding-top: 10px;
      border-top: 1px solid var(--ft-wheat-dark);
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 700;
    }}
    .paper-link-btn {{
      padding: 5px 11px;
      border: 1px solid var(--ft-rule-dark);
      color: var(--ft-ink);
      background: transparent;
      transition: all 0.14s ease;
    }}
    .paper-link-btn:hover {{ background: var(--ft-ink); color: #FFF8F2; }}
    .paper-link-btn.primary {{ background: var(--ft-oxford); border-color: var(--ft-oxford); color: #FFF8F2; }}
    .paper-link-btn.primary:hover {{ opacity: 0.9; }}

    .keywords-row {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 2px; }}
    .kw-tag {{
      font-family: var(--font-sans);
      font-size: 11.5px;
      padding: 2px 8px;
      background: var(--ft-wheat);
      color: var(--ft-body);
      border: 1px solid var(--ft-wheat-dark);
      cursor: pointer;
      transition: all 0.14s ease;
    }}
    .kw-tag:hover, .kw-tag.active {{
      background: var(--ft-claret);
      border-color: var(--ft-claret);
      color: #FFF8F2;
    }}
    .char-badge {{
      font-family: 'Consolas', monospace;
      font-size: 11px;
      padding: 2px 6px;
      background: var(--ft-oxford-soft);
      color: var(--ft-oxford);
      border: 1px solid rgba(13, 118, 128, 0.25);
    }}

    .empty-state {{
      padding: 36px;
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

    /* WSJ Theme Overrides */
    html[data-theme="wsj"] body {{ line-height: 1.58; }}
    html[data-theme="wsj"] .edition-switcher {{ background-color: #111111; border-bottom-color: #333333; }}
    html[data-theme="wsj"] .edition-switcher-link.active {{ color: #FFFFFF; border-bottom-color: #C00000; background-color: rgba(192, 0, 0, 0.18); }}
    html[data-theme="wsj"] .top-bar {{ background-color: #F4F4F4; color: #111111; border-bottom: 1.5px solid #111111; }}
    html[data-theme="wsj"] .pipeline-pill {{ background: #EAEAEA !important; color: #111111 !important; border: 1px solid #D6D6D6; border-radius: 0 !important; }}
    html[data-theme="wsj"] .pipeline-pill strong {{ color: #C00000 !important; }}
    html[data-theme="wsj"] .masthead {{ border-top: 2px solid #111111; border-bottom: 3px double #111111; padding-top: 16px; }}
    html[data-theme="wsj"] .masthead-title {{ font-family: 'Playfair', 'Noto Serif KR', Georgia, serif; font-variation-settings: 'wdth' 87.5, 'opsz' 72; font-weight: 900; letter-spacing: 0.05em; transform: scaleY(1.08); display: inline-block; }}
    html[data-theme="wsj"] .nav-wrap {{ background: rgba(255, 255, 255, 0.98) !important; }}
    html[data-theme="wsj"] .article-card,
    html[data-theme="wsj"] .highlight-card,
    html[data-theme="wsj"] .lead-card,
    html[data-theme="wsj"] .paper-card {{ background: #FFFFFF !important; border: 1px solid #D6D6D6 !important; border-top: 2px solid #111111 !important; border-radius: 0 !important; }}
    html[data-theme="wsj"] .editorial-box,
    html[data-theme="wsj"] .desk-brief-box {{ background: #F4F4F4 !important; border: 1px solid #D6D6D6 !important; border-top: 2px solid #C00000 !important; border-left: 1px solid #D6D6D6 !important; }}
    html[data-theme="wsj"] .takeaway-box,
    html[data-theme="wsj"] .editor-callout {{ background: #F4F4F4 !important; color: #111111 !important; border-left: 2px solid #C00000 !important; }}
    html[data-theme="wsj"] .theme-label.active {{ color: #FF6B6B; }}
    html[data-theme="wsj"] .switch-track input:checked + .switch-thumb {{ background-color: #C00000; }}

    /* Header Controls (Theme Switch + Font Scale) */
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
    @media print {{ .edition-switcher, .top-bar, .font-scale-ctrl {{ display: none !important; }} }}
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
          <a class="edition-switcher-link" href="weekly-youtube-curation.html">경제·지정학 지정채널 요약</a>
          <a class="edition-switcher-link" href="weekly_youtube_curation_agent.html">에이전트 편집국 큐레이션</a>
          <a class="edition-switcher-link active" href="weekly_ai_tech_brief.html" aria-current="page">AI 기술 브리프</a>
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
      <div>FRONTIER AI INTELLIGENCE · ISSUE #{iso_week} · {date_range_str}</div>
      <div class="pipeline-pill">
        <span>프론티어 영상 <strong>{total_videos_approved}</strong>편 (후보 {total_videos_discovered})</span>
        <span>|</span>
        <span>AI 기술 논문 <strong>{total_papers_approved}</strong>편 (후보 {edition.papers_discovered})</span>
      </div>
    </div>
  </div>

  <header class="masthead">
    <div class="masthead-kicker">FRONTIER AI SPEAKERS (YOUTUBE · X) &amp; WEEKLY RESEARCH PAPERS</div>
    <h1 class="masthead-title" id="pub-title"></h1>
    <p class="masthead-sub" id="pub-sub"></p>
    <div class="edition-banner" id="edition-headline"></div>
    <div class="masthead-meta">
      <span>수집 기간: {date_range_str} (최근 {edition.days}일)</span>
      <span>대상: OpenAI · Anthropic · Google DeepMind/Gemini · xAI 전·현직 네임드 연사 &amp; arXiv/HF 최신 논문</span>
      <span>생성 시각: {generated_str}</span>
    </div>
  </header>

  <nav class="nav-wrap">
    <div class="nav-inner">
      <div class="nav-tabs" id="nav-tabs"></div>
      <div class="nav-controls">
        <input id="search-input" class="search-input" type="search" placeholder="연사·논문·키워드 검색..." />
        <select id="sort-select" class="sort-select"></select>
      </div>
    </div>
  </nav>

  <main class="container" id="app-root"></main>

  <footer>
    <span>WEEKLY AI TECHNOLOGY BRIEF — Frontier AI Videos &amp; Research Papers</span>
    <span>YouTube · X · Hugging Face Daily Papers · arXiv · Generated {generated_str}</span>
  </footer>

  <script id="edition-data" type="application/json">{edition_json}</script>
  <script>
    const EDITION = JSON.parse(document.getElementById('edition-data').textContent);

    const state = {{
      activeTab: 'videos',   // 'videos' | 'papers'
      search: '',
      videoPlatform: 'all',  // 'all' | 'youtube' | 'x'
      videoKeyword: null,
      videoSort: 'rank',
      paperCategory: 'all',
      paperKeyword: null,
      paperSort: 'impact',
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

    function countKeywords(items) {{
      const map = new Map();
      for (const item of items || []) {{
        for (const kw of item.keywords || []) {{
          const clean = kw.trim();
          if (!clean) continue;
          map.set(clean, (map.get(clean) || 0) + 1);
        }}
      }}
      return Array.from(map.entries()).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    }}

    function countCategories(papers) {{
      const map = new Map();
      for (const p of papers || []) {{
        const c = (p.category || '기타').trim();
        map.set(c, (map.get(c) || 0) + 1);
      }}
      return Array.from(map.entries()).sort((a, b) => b[1] - a[1]);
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

    function renderThumb(v) {{
      if (v.thumbnail) {{
        return `
          <a class="thumb-wrap" href="${{esc(v.url)}}" target="_blank" rel="noopener">
            <img src="${{esc(v.thumbnail)}}" alt="${{esc(v.headline)}}" loading="lazy" />
            ${{v.duration_label ? `<span class="duration-tag">${{esc(v.duration_label)}}</span>` : ''}}
          </a>
        `;
      }}
      return `
        <a class="thumb-wrap" href="${{esc(v.url)}}" target="_blank" rel="noopener">
          <div class="x-poster">
            <div class="x-poster-mark">𝕏 VIDEO</div>
            <div class="x-poster-sub">${{esc(v.channel_name)}}</div>
          </div>
        </a>
      `;
    }}

    function renderPlatformBadge(platform) {{
      if (platform === 'x') {{
        return `<span class="platform-badge x">𝕏 (Twitter)</span>`;
      }}
      return `<span class="platform-badge yt">YouTube</span>`;
    }}

    function renderLeadVideoCard(v) {{
      if (!v) return '';
      return `
        <article class="lead-card">
          <div class="lead-badge">
            <span class="badge-pill" style="background:#990F3D;">FRONT PAGE LEAD STORY</span>
            ${{renderPlatformBadge(v.platform)}}
            <span class="badge-pill" style="background:#0D7680;">Tier ${{esc(v.authority_tier)}}</span>
          </div>
          ${{renderThumb(v)}}
          <a href="${{esc(v.url)}}" target="_blank" rel="noopener">
            <h2 class="lead-headline">${{esc(v.headline)}}</h2>
          </a>
          <p class="subheadline">${{esc(v.subheadline)}}</p>
          <div class="meta-row">
            <strong>${{esc(v.speaker_or_institution)}}</strong>
            <span>· ${{esc(v.channel_name)}}</span>
            <span>· ${{esc(v.published_date)}}</span>
            <span class="score-chip">에디터 ${{v.editor_score}}점 / 영향력 ${{v.impact_score}}점</span>
          </div>
          <p class="summary-text">${{esc(v.executive_summary)}}</p>
          ${{v.key_takeaway ? `<div class="takeaway-box"><strong>핵심 시사점:</strong> ${{esc(v.key_takeaway)}}</div>` : ''}}
          ${{v.editor_note ? `<div class="editor-callout"><strong>에디터 한줄평:</strong> ${{esc(v.editor_note)}}</div>` : ''}}
          ${{renderTopics(v.key_topics)}}
          ${{v.selection_reason ? `<div class="agent-reason"><strong>선별 사유:</strong> ${{esc(v.selection_reason)}}</div>` : ''}}
        </article>
      `;
    }}

    function renderHighlightVideoCard(v) {{
      return `
        <article class="highlight-card">
          <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
            ${{renderPlatformBadge(v.platform)}}
            <span class="score-chip" style="font-size:11px;">에디터 ${{v.editor_score}}점</span>
            <span style="font-family:var(--font-sans); font-size:11.5px; color:var(--ft-muted);">${{esc(v.speaker_or_institution)}} · ${{esc(v.published_date)}}</span>
          </div>
          <div class="highlight-top">
            ${{renderThumb(v)}}
            <div>
              <a href="${{esc(v.url)}}" target="_blank" rel="noopener">
                <h3 class="highlight-headline">${{esc(v.headline)}}</h3>
              </a>
              <p class="summary-text" style="font-size:13.5px; margin-top:5px;">${{esc(v.executive_summary)}}</p>
            </div>
          </div>
          ${{v.editor_note ? `<div class="editor-callout" style="font-size:12px;"><strong>에디터:</strong> ${{esc(v.editor_note)}}</div>` : ''}}
          ${{renderTopics((v.key_topics || []).slice(0, 3))}}
        </article>
      `;
    }}

    function renderVideoArticleCard(v) {{
      return `
        <article class="article-card">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
            <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
              <span class="badge-pill" style="background:#0D7680;">#${{v.rank}}</span>
              ${{renderPlatformBadge(v.platform)}}
              <span class="score-chip">에디터 ${{v.editor_score}}점 · 영향력 ${{v.impact_score}}점</span>
            </div>
            <span style="font-family:var(--font-sans); font-size:12px; color:var(--ft-muted);">${{esc(v.published_date)}}</span>
          </div>
          ${{renderThumb(v)}}
          <a href="${{esc(v.url)}}" target="_blank" rel="noopener">
            <h3 class="article-headline">${{esc(v.headline)}}</h3>
          </a>
          <p class="subheadline" style="font-size:14px;">${{esc(v.subheadline)}}</p>
          <div class="meta-row">
            <strong>${{esc(v.speaker_or_institution)}}</strong>
            <span class="score-chip" style="background:#262A33; color:#FFF8F2; border-color:#262A33;">Tier ${{esc(v.authority_tier)}}</span>
            <span>· ${{esc(v.channel_name)}}</span>
            ${{v.authority_match ? `<span>· ${{esc(v.authority_match)}}</span>` : ''}}
          </div>
          <p class="summary-text">${{esc(v.executive_summary)}}</p>
          ${{v.key_takeaway ? `<div class="takeaway-box"><strong>핵심 시사점:</strong> ${{esc(v.key_takeaway)}}</div>` : ''}}
          ${{v.editor_note ? `<div class="editor-callout"><strong>에디터 한줄평:</strong> ${{esc(v.editor_note)}}</div>` : ''}}
          ${{renderTopics(v.key_topics)}}
          <div class="keywords-row">
            ${{(v.keywords || []).map(k => `<button type="button" class="kw-tag ${{state.videoKeyword === k ? 'active' : ''}}" data-vkw="${{esc(k)}}">#${{esc(k)}}</button>`).join('')}}
          </div>
          ${{v.selection_reason ? `<div class="agent-reason"><strong>데스크 선별 사유:</strong> ${{esc(v.selection_reason)}}</div>` : ''}}
        </article>
      `;
    }}

    function renderPaperCard(p) {{
      const contribs = (p.key_contributions || []).length
        ? `<ul class="paper-contribs">${{p.key_contributions.map(c => `<li>${{esc(c)}}</li>`).join('')}}</ul>`
        : '';
      return `
        <article class="paper-card">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
            <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
              <span class="badge-pill" style="background:#0D7680;">${{esc(p.category)}}</span>
              <span class="score-chip">arXiv:${{esc(p.arxiv_id)}}</span>
              <span class="score-chip">영향력 ${{p.impact_score}}점</span>
              ${{p.upvotes > 0 ? `<span class="score-chip">▲ ${{p.upvotes}}</span>` : ''}}
            </div>
            <div style="display:flex; gap:6px; align-items:center;">
              <span class="char-badge">${{p.summary_char_count}}자 / 1,000자</span>
              <span style="font-family:var(--font-sans); font-size:12px; color:var(--ft-muted);">${{esc(p.published_date)}}</span>
            </div>
          </div>

          <a href="${{esc(p.arxiv_url)}}" target="_blank" rel="noopener">
            <h3 class="paper-title-ko">${{esc(p.title_ko)}}</h3>
          </a>
          <div class="paper-title-en">${{esc(p.title_en)}}</div>

          <div class="meta-row">
            ${{p.affiliation ? `<strong>${{esc(p.affiliation)}}</strong><span>·</span>` : ''}}
            <span>${{esc(p.authors_short)}}</span>
          </div>

          ${{p.one_line_takeaway ? `<div class="takeaway-box"><strong>핵심 의의:</strong> ${{esc(p.one_line_takeaway)}}</div>` : ''}}

          <p class="paper-summary">${{esc(p.summary_ko)}}</p>

          ${{contribs}}

          <div class="keywords-row">
            ${{(p.keywords || []).map(k => `<button type="button" class="kw-tag ${{state.paperKeyword === k ? 'active' : ''}}" data-pkw="${{esc(k)}}">#${{esc(k)}}</button>`).join('')}}
          </div>

          <div class="paper-links">
            <a class="paper-link-btn primary" href="${{esc(p.arxiv_url)}}" target="_blank" rel="noopener">arXiv 원문 보기 →</a>
            <a class="paper-link-btn" href="${{esc(p.pdf_url)}}" target="_blank" rel="noopener">PDF 다운로드</a>
            ${{p.github_url ? `<a class="paper-link-btn" href="${{esc(p.github_url)}}" target="_blank" rel="noopener">GitHub${{p.github_stars ? ' ★' + p.github_stars : ''}}</a>` : ''}}
            ${{p.project_url ? `<a class="paper-link-btn" href="${{esc(p.project_url)}}" target="_blank" rel="noopener">Project Page</a>` : ''}}
          </div>
        </article>
      `;
    }}

    function renderEditorialNote() {{
      return `
        <section class="editorial-box">
          <div class="editorial-header">
            <span class="editorial-label">CHIEF AI EDITOR'S WEEKLY BRIEF · 수석 에디터 총평</span>
            <span style="font-family:var(--font-sans); font-size:12px; color:var(--ft-muted);">프론티어 연사 영상 + 핵심 논문 종합</span>
          </div>
          <p class="editorial-text">${{esc(EDITION.editors_note)}}</p>
        </section>
      `;
    }}

    function renderVideosTab() {{
      const allVideos = EDITION.videos || [];
      const ytCount = allVideos.filter(v => v.platform === 'youtube').length;
      const xCount = allVideos.filter(v => v.platform === 'x').length;
      const kwCounts = countKeywords(allVideos);

      const filtered = allVideos.filter(v => {{
        if (state.videoPlatform !== 'all' && v.platform !== state.videoPlatform) return false;
        if (state.videoKeyword && !(v.keywords || []).includes(state.videoKeyword)) return false;
        if (state.search.trim()) {{
          const q = state.search.trim().toLowerCase();
          const hay = [
            v.headline, v.subheadline, v.executive_summary, v.channel_name,
            v.speaker_or_institution, v.original_title, v.editor_note,
            ...(v.keywords || []),
          ].join(' ').toLowerCase();
          if (!hay.includes(q)) return false;
        }}
        return true;
      }});

      const sorted = [...filtered];
      if (state.videoSort === 'editor_score') {{
        sorted.sort((a, b) => b.editor_score - a.editor_score || a.rank - b.rank);
      }} else if (state.videoSort === 'newest') {{
        sorted.sort((a, b) => b.published_iso.localeCompare(a.published_iso));
      }} else if (state.videoSort === 'views') {{
        sorted.sort((a, b) => b.view_count - a.view_count);
      }} else {{
        sorted.sort((a, b) => a.rank - b.rank);
      }}

      const hasFilter = Boolean(state.search.trim() || state.videoPlatform !== 'all' || state.videoKeyword);

      let html = renderEditorialNote();
      html += `
        <div class="filter-panel">
          <div class="filter-row">
            <span class="filter-label">플랫폼 필터</span>
            <button type="button" class="filter-pill cat-pill ${{state.videoPlatform === 'all' ? 'active' : ''}}" data-vplat="all">전체 <span class="filter-count">(${{allVideos.length}})</span></button>
            <button type="button" class="filter-pill cat-pill ${{state.videoPlatform === 'youtube' ? 'active' : ''}}" data-vplat="youtube">YouTube <span class="filter-count">(${{ytCount}})</span></button>
            <button type="button" class="filter-pill cat-pill ${{state.videoPlatform === 'x' ? 'active' : ''}}" data-vplat="x">𝕏 (Twitter) <span class="filter-count">(${{xCount}})</span></button>
          </div>
          ${{kwCounts.length ? `
          <div class="filter-row">
            <span class="filter-label">키워드 필터</span>
            <button type="button" class="filter-pill ${{state.videoKeyword === null ? 'active' : ''}}" data-vkw="">전체 보기</button>
            ${{kwCounts.slice(0, 18).map(([kw, cnt]) => `
              <button type="button" class="filter-pill ${{state.videoKeyword === kw ? 'active' : ''}}" data-vkw="${{esc(kw)}}">#${{esc(kw)}} <span class="filter-count">(${{cnt}})</span></button>
            `).join('')}}
          </div>` : ''}}
        </div>
      `;

      if (hasFilter) {{
        html += `
          <div class="active-filter-banner">
            <span>필터 적용 결과: <strong>${{sorted.length}}편</strong> / 전체 ${{allVideos.length}}편</span>
            <button type="button" class="reset-btn" id="reset-video-filters">필터 초기화</button>
          </div>
        `;
      }}

      if (!hasFilter && EDITION.lead_video) {{
        html += `
          <section class="front-page">
            <div>${{renderLeadVideoCard(EDITION.lead_video)}}</div>
            <div class="highlights-col">
              <div class="highlights-header">FRONT PAGE HIGHLIGHTS · 이번 주 핵심 AI 연사 대담</div>
              ${{(EDITION.front_highlights || []).map(renderHighlightVideoCard).join('')}}
            </div>
          </section>
        `;
      }}

      html += `
        <section>
          <div class="section-header">
            <div class="section-title-group">
              <h2 class="section-title">프론티어 AI 연사 영상</h2>
              <span class="section-title-en">FRONTIER AI TALKS &amp; KEYNOTES</span>
            </div>
            <div class="section-funnel">
              후보 ${{EDITION.stats.videos_discovered}}편 (YouTube ${{EDITION.stats.yt_discovered}} · X ${{EDITION.stats.x_discovered}}) → 최종 <strong>${{EDITION.stats.videos_approved}}</strong>편
            </div>
          </div>
          ${{EDITION.video_desk_brief ? `<div class="desk-brief-box"><strong>영상 데스크 브리프:</strong> ${{esc(EDITION.video_desk_brief)}}</div>` : ''}}
          ${{sorted.length
            ? `<div class="articles-grid">${{sorted.map(renderVideoArticleCard).join('')}}</div>`
            : `<div class="empty-state">선택한 필터 조건에 해당하는 프론티어 AI 영상이 없습니다.</div>`
          }}
        </section>
      `;
      return html;
    }}

    function renderPapersTab() {{
      const allPapers = EDITION.papers || [];
      const catCounts = countCategories(allPapers);
      const kwCounts = countKeywords(allPapers);

      const filtered = allPapers.filter(p => {{
        if (state.paperCategory !== 'all' && p.category !== state.paperCategory) return false;
        if (state.paperKeyword && !(p.keywords || []).includes(state.paperKeyword)) return false;
        if (state.search.trim()) {{
          const q = state.search.trim().toLowerCase();
          const hay = [
            p.title_ko, p.title_en, p.summary_ko, p.one_line_takeaway,
            p.authors_short, p.affiliation, p.category, p.arxiv_id,
            ...(p.keywords || []),
            ...(p.key_contributions || []),
          ].join(' ').toLowerCase();
          if (!hay.includes(q)) return false;
        }}
        return true;
      }});

      const sorted = [...filtered];
      if (state.paperSort === 'newest') {{
        sorted.sort((a, b) => b.published_iso.localeCompare(a.published_iso));
      }} else if (state.paperSort === 'upvotes') {{
        sorted.sort((a, b) => b.upvotes - a.upvotes || b.impact_score - a.impact_score);
      }} else {{
        sorted.sort((a, b) => b.impact_score - a.impact_score || b.upvotes - a.upvotes);
      }}

      const hasFilter = Boolean(state.search.trim() || state.paperCategory !== 'all' || state.paperKeyword);

      let html = renderEditorialNote();
      html += `
        <div class="filter-panel">
          <div class="filter-row">
            <span class="filter-label">분야 필터</span>
            <button type="button" class="filter-pill cat-pill ${{state.paperCategory === 'all' ? 'active' : ''}}" data-pcat="all">전체 분야 <span class="filter-count">(${{allPapers.length}})</span></button>
            ${{catCounts.map(([cat, cnt]) => `
              <button type="button" class="filter-pill cat-pill ${{state.paperCategory === cat ? 'active' : ''}}" data-pcat="${{esc(cat)}}">${{esc(cat)}} <span class="filter-count">(${{cnt}})</span></button>
            `).join('')}}
          </div>
          <div class="filter-row">
            <span class="filter-label">키워드 필터</span>
            <button type="button" class="filter-pill ${{state.paperKeyword === null ? 'active' : ''}}" data-pkw="">전체 키워드</button>
            ${{kwCounts.map(([kw, cnt]) => `
              <button type="button" class="filter-pill ${{state.paperKeyword === kw ? 'active' : ''}}" data-pkw="${{esc(kw)}}">#${{esc(kw)}} <span class="filter-count">(${{cnt}})</span></button>
            `).join('')}}
          </div>
        </div>
      `;

      if (hasFilter) {{
        html += `
          <div class="active-filter-banner">
            <span>논문 필터 결과: <strong>${{sorted.length}}편</strong> / 전체 ${{allPapers.length}}편
              ${{state.paperCategory !== 'all' ? ` · 분야: <strong>${{esc(state.paperCategory)}}</strong>` : ''}}
              ${{state.paperKeyword ? ` · 키워드: <strong>#${{esc(state.paperKeyword)}}</strong>` : ''}}
            </span>
            <button type="button" class="reset-btn" id="reset-paper-filters">필터 초기화</button>
          </div>
        `;
      }}

      html += `
        <section>
          <div class="section-header">
            <div class="section-title-group">
              <h2 class="section-title">주간 AI 기술 논문 브리프</h2>
              <span class="section-title-en">AI RESEARCH PAPERS (1,000자 이내 요약)</span>
            </div>
            <div class="section-funnel">
              후보 ${{EDITION.stats.papers_discovered}}편 (HF Daily Papers · arXiv) → 최종 <strong>${{EDITION.stats.papers_approved}}</strong>편
            </div>
          </div>
          ${{EDITION.paper_desk_brief ? `<div class="desk-brief-box"><strong>논문 데스크 브리프:</strong> ${{esc(EDITION.paper_desk_brief)}}</div>` : ''}}
          ${{sorted.length
            ? `<div class="papers-grid">${{sorted.map(renderPaperCard).join('')}}</div>`
            : `<div class="empty-state">선택한 키워드 또는 검색 조건에 해당하는 논문이 없습니다.</div>`
          }}
        </section>
      `;
      return html;
    }}

    function syncSortSelect() {{
      const sel = document.getElementById('sort-select');
      const searchInput = document.getElementById('search-input');
      if (state.activeTab === 'videos') {{
        searchInput.placeholder = '연사·채널·영상 키워드 검색...';
        sel.innerHTML = `
          <option value="rank">에디터 순위순</option>
          <option value="editor_score">에디터 평점순</option>
          <option value="newest">최신순</option>
          <option value="views">조회수순</option>
        `;
        sel.value = state.videoSort;
      }} else {{
        searchInput.placeholder = '논문 제목·저자·기관·키워드 검색...';
        sel.innerHTML = `
          <option value="impact">기술 영향력순</option>
          <option value="newest">최신 발행순</option>
          <option value="upvotes">커뮤니티 추천순</option>
        `;
        sel.value = state.paperSort;
      }}
    }}

    function renderNavTabs() {{
      const tabs = [
        {{ id: 'videos', label: `AI 관련 영상 (${{EDITION.stats.videos_approved}})` }},
        {{ id: 'papers', label: `AI 기술 논문 (${{EDITION.stats.papers_approved}})` }},
      ];
      const wrap = document.getElementById('nav-tabs');
      wrap.innerHTML = tabs.map(t => `
        <button type="button" class="nav-tab ${{state.activeTab === t.id ? 'active' : ''}}" data-tab="${{t.id}}">${{esc(t.label)}}</button>
      `).join('');
      wrap.querySelectorAll('.nav-tab').forEach(btn => {{
        btn.addEventListener('click', () => {{
          state.activeTab = btn.dataset.tab;
          state.search = '';
          document.getElementById('search-input').value = '';
          syncSortSelect();
          render();
          window.scrollTo({{ top: 0, behavior: 'smooth' }});
        }});
      }});
    }}

    function bindDynamicControls() {{
      document.querySelectorAll('[data-vplat]').forEach(btn => {{
        btn.addEventListener('click', () => {{
          state.videoPlatform = btn.dataset.vplat;
          render();
        }});
      }});
      document.querySelectorAll('[data-vkw]').forEach(btn => {{
        btn.addEventListener('click', () => {{
          const val = btn.dataset.vkw;
          state.videoKeyword = val ? (state.videoKeyword === val ? null : val) : null;
          render();
        }});
      }});
      document.querySelectorAll('[data-pcat]').forEach(btn => {{
        btn.addEventListener('click', () => {{
          state.paperCategory = btn.dataset.pcat;
          render();
        }});
      }});
      document.querySelectorAll('[data-pkw]').forEach(btn => {{
        btn.addEventListener('click', () => {{
          const val = btn.dataset.pkw;
          state.paperKeyword = val ? (state.paperKeyword === val ? null : val) : null;
          render();
        }});
      }});
      const rv = document.getElementById('reset-video-filters');
      if (rv) rv.addEventListener('click', () => {{
        state.videoPlatform = 'all';
        state.videoKeyword = null;
        state.search = '';
        document.getElementById('search-input').value = '';
        render();
      }});
      const rp = document.getElementById('reset-paper-filters');
      if (rp) rp.addEventListener('click', () => {{
        state.paperCategory = 'all';
        state.paperKeyword = null;
        state.search = '';
        document.getElementById('search-input').value = '';
        render();
      }});
    }}

    function render() {{
      renderNavTabs();
      const root = document.getElementById('app-root');
      root.innerHTML = state.activeTab === 'videos' ? renderVideosTab() : renderPapersTab();
      bindDynamicControls();
    }}

    document.getElementById('pub-title').textContent = EDITION.publication_title;
    document.getElementById('pub-sub').textContent = EDITION.publication_subtitle;
    document.getElementById('edition-headline').textContent = EDITION.edition_headline;

    document.getElementById('search-input').addEventListener('input', e => {{
      state.search = e.target.value;
      render();
    }});
    document.getElementById('sort-select').addEventListener('change', e => {{
      if (state.activeTab === 'videos') state.videoSort = e.target.value;
      else state.paperSort = e.target.value;
      render();
    }});

    syncSortSelect();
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


def write_ai_tech_brief_html(
    edition: AITechBriefEdition,
    output_path: str | Path,
) -> Path:
    """Render and write WEEKLY AI TECHNOLOGY BRIEF HTML file."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    html = render_ai_tech_brief_html(edition)
    path.write_text(html, encoding="utf-8")
    return path
