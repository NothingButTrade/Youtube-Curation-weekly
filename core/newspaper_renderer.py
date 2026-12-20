"""Financial Times-inspired Weekly Newspaper HTML Dashboard Renderer."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.newspaper_summarizer import (
    NewspaperArticleRecord,
    normalize_timestamp,
    timestamp_to_seconds,
)

KST = timezone(timedelta(hours=9))


def _serialize_articles(articles: list[NewspaperArticleRecord]) -> list[dict]:
    """Convert NewspaperArticleRecord list into frontend-ready JSON dicts."""
    payload: list[dict] = []
    for art in articles:
        pub_kst = art.published_at.astimezone(KST)
        topics_data = []
        for t in art.key_topics:
            sec = timestamp_to_seconds(t.timestamp)
            ts_label = normalize_timestamp(t.timestamp)
            topics_data.append(
                {
                    "timestamp": ts_label,
                    "seconds": sec,
                    "url": f"https://www.youtube.com/watch?v={art.video_id}&t={sec}s",
                    "topic": t.topic,
                }
            )
        payload.append(
            {
                "video_id": art.video_id,
                "agent_id": art.agent_id,
                "agent_name": art.agent_name,
                "institution": art.institution,
                "original_title": art.original_title,
                "url": art.url,
                "thumbnail": f"https://i.ytimg.com/vi/{art.video_id}/hqdefault.jpg",
                "published_iso": pub_kst.isoformat(),
                "published_date": pub_kst.strftime("%Y.%m.%d"),
                "published_short": pub_kst.strftime("%m월 %d일 (%a)"),
                "published_full": pub_kst.strftime("%Y년 %m월 %d일 %H:%M KST"),
                "headline": art.headline,
                "subheadline": art.subheadline,
                "executive_summary": art.executive_summary,
                "key_topics": topics_data,
                "keywords": art.keywords,
                "category": art.category,
            }
        )
    return payload


def render_weekly_newspaper_html(
    articles: list[NewspaperArticleRecord],
    days: int = 7,
    generated_at: datetime | None = None,
) -> str:
    """Render a standalone Financial Times-styled weekly newspaper HTML dashboard."""
    now_kst = (generated_at or datetime.now(timezone.utc)).astimezone(KST)
    start_kst = now_kst - timedelta(days=days)

    iso_year, iso_week, _ = now_kst.isocalendar()
    issue_number = iso_week
    date_range_str = f"{start_kst.strftime('%Y년 %m월 %d일')} — {now_kst.strftime('%Y년 %m월 %d일')}"
    generated_str = now_kst.strftime("%Y.%m.%d %H:%M KST")

    serialized = _serialize_articles(articles)
    inst_counts = Counter(a["institution"] for a in serialized)
    kw_counts = Counter(kw for a in serialized for kw in a["keywords"])
    top_keywords = [kw for kw, _ in kw_counts.most_common(6)]

    # Safe JSON embedding inside <script>
    articles_json = json.dumps(serialized, ensure_ascii=False).replace("</", "<\\/")

    meta_json = json.dumps(
        {
            "total_articles": len(serialized),
            "total_institutions": len(inst_counts),
            "total_keywords": len(kw_counts),
            "top_keywords": top_keywords,
            "date_range": date_range_str,
            "generated_at": generated_str,
            "days": days,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="ko" data-theme="ft">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>THE WEEKLY BRIEFING — 주간 글로벌 경제·지정학 유튜브 신문</title>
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
      /* Financial Times Signature Palette */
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
      --font-serif: Georgia, 'Gowun Batang', 'Times New Roman', 'Batang', serif;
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

    html[data-theme="wsj"] body {{ line-height: 1.56; }}
    html[data-theme="wsj"] .edition-switcher {{ background-color: #111111; border-bottom-color: #333333; }}
    html[data-theme="wsj"] .edition-switcher-link.active {{ color: #FFFFFF; border-bottom-color: #C00000; background-color: rgba(192, 0, 0, 0.18); }}
    html[data-theme="wsj"] .top-bar {{ background-color: #F4F4F4; color: #111111; border-bottom: 1.5px solid #111111; font-variant-numeric: tabular-nums; letter-spacing: 0.04em; }}
    html[data-theme="wsj"] .badge-live {{ background-color: #C00000; color: #FFFFFF; border-radius: 0; }}
    html[data-theme="wsj"] .masthead {{ border-top: 2px solid #111111; border-bottom: 3px double #111111; padding-top: 16px; }}
    html[data-theme="wsj"] .masthead-title {{ font-family: 'Playfair', 'Noto Serif KR', Georgia, serif; font-variation-settings: 'wdth' 87.5, 'opsz' 72; font-weight: 900; letter-spacing: 0.05em; transform: scaleY(1.08); display: inline-block; }}
    html[data-theme="wsj"] .section-nav,
    html[data-theme="wsj"] .filter-bar,
    html[data-theme="wsj"] .sticky-nav {{ background: rgba(255, 255, 255, 0.98) !important; border-color: #D6D6D6; }}
    html[data-theme="wsj"] .article-card,
    html[data-theme="wsj"] .brief-card,
    html[data-theme="wsj"] .lead-card {{ background: #FFFFFF !important; border: none !important; border-top: 1.5px solid #111111 !important; border-bottom: 1px solid #D6D6D6 !important; border-right: 1px solid #D6D6D6 !important; border-radius: 0 !important; }}
    html[data-theme="wsj"] .article-card:hover {{ background: #FAFAFA !important; }}
    html[data-theme="wsj"] .takeaway-box,
    html[data-theme="wsj"] .key-point-box,
    html[data-theme="wsj"] .summary-box {{ background: #F4F4F4 !important; border-left: 2px solid #C00000 !important; border-radius: 0 !important; }}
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

    * {{
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }}

    body {{
      background-color: var(--ft-paper);
      color: var(--ft-body);
      font-family: var(--font-serif);
      line-height: 1.65;
      -webkit-font-smoothing: antialiased;
    }}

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

    /* Top Utility Ticker Bar */
    .top-bar {{
      background-color: var(--ft-slate);
      color: #F2DFCE;
      font-family: var(--font-sans);
      font-size: 12px;
      letter-spacing: 0.02em;
      padding: 7px 20px;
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

    .top-bar .ticker-group {{
      display: flex;
      align-items: center;
      gap: 14px;
      flex-wrap: wrap;
    }}

    .top-bar .badge-live {{
      background: var(--ft-claret);
      color: #FFF1E5;
      font-weight: 700;
      padding: 2px 7px;
      font-size: 10.5px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
    }}

    /* Main Newspaper Container */
    .paper-shell {{
      max-width: 1380px;
      margin: 0 auto;
      padding: 0 24px 72px;
    }}

    /* Masthead */
    .masthead {{
      text-align: center;
      padding: 28px 0 18px;
      border-bottom: 4px double var(--ft-rule-dark);
    }}

    .masthead-super {{
      font-family: var(--font-sans);
      font-size: 11.5px;
      font-weight: 600;
      letter-spacing: 0.16em;
      text-transform: uppercase;
      color: var(--ft-claret);
      margin-bottom: 6px;
    }}

    .masthead-title {{
      font-family: var(--font-display);
      font-size: clamp(32px, 5vw, 56px);
      font-weight: 900;
      letter-spacing: 0.04em;
      color: var(--ft-ink);
      line-height: 1.08;
      margin-bottom: 8px;
    }}

    .masthead-subtitle {{
      font-family: var(--font-serif);
      font-size: 15px;
      color: var(--ft-muted);
      font-style: italic;
      margin-bottom: 16px;
    }}

    .masthead-meta {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      border-top: 1px solid var(--ft-rule);
      padding-top: 10px;
      font-family: var(--font-sans);
      font-size: 12.5px;
      color: var(--ft-body);
    }}

    .masthead-meta strong {{
      color: var(--ft-ink);
    }}

    /* Summary KPI Strip */
    .briefing-strip {{
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 0;
      background: var(--ft-wheat);
      border-bottom: 1px solid var(--ft-rule);
      font-family: var(--font-sans);
    }}

    .kpi-cell {{
      padding: 12px 16px;
      border-right: 1px solid var(--ft-rule);
    }}

    .kpi-cell:last-child {{
      border-right: none;
    }}

    .kpi-label {{
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--ft-muted);
      margin-bottom: 3px;
    }}

    .kpi-value {{
      font-family: var(--font-display);
      font-size: 20px;
      font-weight: 700;
      color: var(--ft-ink);
    }}

    .kpi-sub {{
      font-size: 11.5px;
      color: var(--ft-muted);
      margin-top: 2px;
    }}

    /* Sticky Control & Classification Bar */
    .controls-panel {{
      position: sticky;
      top: 0;
      z-index: 40;
      background: rgba(255, 241, 229, 0.96);
      backdrop-filter: blur(6px);
      border-bottom: 2px solid var(--ft-rule-dark);
      padding: 14px 0 12px;
      margin-bottom: 26px;
      font-family: var(--font-sans);
    }}

    .controls-row-top {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 12px;
    }}

    .view-switcher {{
      display: inline-flex;
      background: var(--ft-wheat);
      border: 1px solid var(--ft-rule);
      padding: 3px;
      gap: 3px;
    }}

    .view-btn {{
      border: none;
      background: transparent;
      color: var(--ft-body);
      font-family: var(--font-sans);
      font-size: 13px;
      font-weight: 600;
      padding: 6px 14px;
      cursor: pointer;
      transition: all 0.15s ease;
    }}

    .view-btn:hover {{
      color: var(--ft-ink);
      background: rgba(255, 255, 255, 0.45);
    }}

    .view-btn.active {{
      background: var(--ft-ink);
      color: var(--ft-paper);
    }}

    .section-tabs {{
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
    }}

    .section-tab {{
      border: 1px solid var(--ft-rule);
      background: var(--ft-paper-light);
      color: var(--ft-body);
      font-family: var(--font-sans);
      font-size: 12.5px;
      font-weight: 600;
      padding: 6px 12px;
      cursor: pointer;
      transition: all 0.15s ease;
    }}

    .section-tab:hover {{
      border-color: var(--ft-claret);
      color: var(--ft-claret);
    }}

    .section-tab.active {{
      background: var(--ft-claret);
      border-color: var(--ft-claret);
      color: #FFF1E5;
    }}

    .search-tools {{
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }}

    .search-input {{
      font-family: var(--font-sans);
      font-size: 13px;
      padding: 6px 12px;
      border: 1px solid var(--ft-rule);
      background: var(--ft-paper-light);
      color: var(--ft-ink);
      width: 220px;
      outline: none;
    }}

    .search-input:focus {{
      border-color: var(--ft-oxford);
    }}

    .toggle-thumb-btn, .reset-btn {{
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 600;
      padding: 6px 10px;
      border: 1px solid var(--ft-rule);
      background: var(--ft-paper-light);
      color: var(--ft-body);
      cursor: pointer;
    }}

    .toggle-thumb-btn.active {{
      background: var(--ft-oxford);
      border-color: var(--ft-oxford);
      color: #FFFFFF;
    }}

    .reset-btn:hover {{
      border-color: var(--ft-claret);
      color: var(--ft-claret);
    }}

    /* Filter Chips Rows */
    .filter-group {{
      display: flex;
      align-items: flex-start;
      gap: 10px;
      margin-top: 8px;
    }}

    .filter-group-label {{
      font-size: 11.5px;
      font-weight: 700;
      color: var(--ft-muted);
      text-transform: uppercase;
      letter-spacing: 0.05em;
      white-space: nowrap;
      padding-top: 4px;
      min-width: 56px;
    }}

    .chip-strip {{
      display: flex;
      flex-direction: column;
      gap: 6px;
      flex: 1;
    }}

    .chip-subrow {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 5px;
    }}

    .chip-domain-badge {{
      font-family: var(--font-sans);
      font-size: 10.5px;
      font-weight: 700;
      padding: 2px 7px;
      margin-right: 3px;
      white-space: nowrap;
    }}

    .chip-domain-badge.econ {{
      background: var(--ft-oxford-soft);
      color: var(--ft-oxford);
      border-left: 3px solid var(--ft-oxford);
    }}

    .chip-domain-badge.geo {{
      background: var(--ft-claret-soft);
      color: var(--ft-claret);
      border-left: 3px solid var(--ft-claret);
    }}

    .chip {{
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 500;
      padding: 3px 10px;
      border: 1px solid var(--ft-rule);
      background: var(--ft-paper-light);
      color: var(--ft-body);
      cursor: pointer;
      transition: all 0.14s ease;
      display: inline-flex;
      align-items: center;
      gap: 5px;
    }}

    .chip:hover {{
      border-color: var(--ft-ink);
      color: var(--ft-ink);
    }}

    .chip .chip-count {{
      font-size: 10.5px;
      color: var(--ft-muted);
      font-weight: 600;
    }}

    .chip.active-inst {{
      background: var(--ft-ink);
      border-color: var(--ft-ink);
      color: var(--ft-paper);
    }}

    .chip.active-inst .chip-count {{
      color: var(--ft-wheat);
    }}

    .chip.active-kw {{
      background: var(--ft-oxford);
      border-color: var(--ft-oxford);
      color: #FFFFFF;
    }}

    .chip.active-kw .chip-count {{
      color: #D2EEF0;
    }}

    .active-status-bar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-family: var(--font-sans);
      font-size: 12.5px;
      color: var(--ft-muted);
      margin-bottom: 18px;
      padding-bottom: 8px;
      border-bottom: 1px solid var(--ft-rule);
    }}

    .active-status-bar strong {{
      color: var(--ft-ink);
    }}

    /* Group Section Header (For Institution / Keyword grouped views) */
    .group-section {{
      margin-bottom: 40px;
    }}

    .group-header {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      border-top: 3px solid var(--ft-ink);
      border-bottom: 1px solid var(--ft-rule);
      padding: 10px 0 8px;
      margin-bottom: 18px;
    }}

    .group-title {{
      font-family: var(--font-display);
      font-size: 23px;
      font-weight: 700;
      color: var(--ft-ink);
      display: flex;
      align-items: center;
      gap: 10px;
    }}

    .group-title .group-kicker {{
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--ft-claret);
    }}

    .group-count {{
      font-family: var(--font-sans);
      font-size: 12.5px;
      font-weight: 600;
      color: var(--ft-muted);
    }}

    /* Newspaper Tile Grid */
    .news-grid {{
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 20px;
      align-items: stretch;
    }}

    /* Article Tile */
    .news-tile {{
      background: var(--ft-paper-light);
      border: 1px solid var(--ft-rule);
      border-top: 3px solid var(--ft-claret);
      padding: 18px 20px 16px;
      display: flex;
      flex-direction: column;
      transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
    }}

    .news-tile.agent-economy {{
      border-top-color: var(--ft-oxford);
    }}

    .news-tile:hover {{
      transform: translateY(-2px);
      box-shadow: 0 8px 22px rgba(26, 24, 22, 0.08);
      border-color: #B5A89C;
    }}

    /* Lead Story Tile (only in default unfiltered grid) */
    .news-tile.is-lead {{
      grid-column: span 2;
      background: #FFFBF7;
      border-top-width: 4px;
      padding: 22px 26px 20px;
    }}

    .news-tile.is-lead .tile-headline {{
      font-size: 26px;
      line-height: 1.3;
    }}

    .news-tile.is-lead .tile-subheadline {{
      font-size: 15.5px;
    }}

    .news-tile.is-lead .tile-summary {{
      font-size: 15px;
    }}

    .tile-meta {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      font-family: var(--font-sans);
      margin-bottom: 10px;
      flex-wrap: wrap;
    }}

    .tile-kicker-wrap {{
      display: flex;
      align-items: center;
      gap: 7px;
      flex-wrap: wrap;
    }}

    .tile-institution {{
      font-size: 11.5px;
      font-weight: 700;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--ft-claret);
      cursor: pointer;
    }}

    .news-tile.agent-economy .tile-institution {{
      color: var(--ft-oxford);
    }}

    .tile-institution:hover {{
      text-decoration: underline;
    }}

    .tile-category {{
      font-size: 10.5px;
      font-weight: 600;
      color: var(--ft-muted);
      background: var(--ft-wheat);
      padding: 1px 6px;
    }}

    .tile-date {{
      font-size: 11.5px;
      color: var(--ft-muted);
      white-space: nowrap;
    }}

    .tile-thumb-wrap {{
      margin-bottom: 12px;
      overflow: hidden;
      border: 1px solid var(--ft-rule);
      display: none;
    }}

    body.show-thumbs .tile-thumb-wrap {{
      display: block;
    }}

    .tile-thumb-wrap img {{
      width: 100%;
      aspect-ratio: 16 / 9;
      object-fit: cover;
      display: block;
      filter: sepia(8%) contrast(1.02);
    }}

    .tile-headline {{
      font-family: var(--font-display);
      font-size: 19.5px;
      font-weight: 700;
      line-height: 1.38;
      color: var(--ft-ink);
      margin-bottom: 7px;
      word-break: keep-all;
    }}

    .tile-headline a {{
      color: inherit;
      text-decoration: none;
    }}

    .tile-headline a:hover {{
      color: var(--ft-claret);
      text-decoration: underline;
      text-underline-offset: 3px;
    }}

    .tile-subheadline {{
      font-family: var(--font-serif);
      font-size: 13.5px;
      font-weight: 600;
      color: var(--ft-muted);
      line-height: 1.5;
      margin-bottom: 11px;
      padding-bottom: 10px;
      border-bottom: 1px dotted var(--ft-rule);
      word-break: keep-all;
    }}

    .tile-summary {{
      font-family: var(--font-serif);
      font-size: 13.8px;
      color: var(--ft-body);
      line-height: 1.72;
      margin-bottom: 14px;
      word-break: keep-all;
    }}

    /* Timestamped Key Topics Box */
    .topics-box {{
      background: rgba(242, 223, 206, 0.45);
      border-left: 2.5px solid var(--ft-oxford);
      padding: 10px 12px;
      margin-bottom: 14px;
      flex-grow: 1;
    }}

    .topics-heading {{
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.05em;
      text-transform: uppercase;
      color: var(--ft-muted);
      margin-bottom: 7px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }}

    .topic-list {{
      list-style: none;
      display: flex;
      flex-direction: column;
      gap: 7px;
    }}

    .topic-item {{
      display: flex;
      align-items: flex-start;
      gap: 8px;
      font-family: var(--font-sans);
      font-size: 12.5px;
      line-height: 1.5;
      color: var(--ft-body);
    }}

    .ts-link {{
      flex-shrink: 0;
      display: inline-flex;
      align-items: center;
      gap: 3px;
      font-family: 'Consolas', 'Courier New', monospace;
      font-size: 11.5px;
      font-weight: 700;
      color: #FFFFFF;
      background: var(--ft-oxford);
      padding: 2px 7px;
      text-decoration: none;
      border-radius: 2px;
      margin-top: 1px;
      transition: background 0.15s ease, transform 0.1s ease;
    }}

    .ts-link:hover {{
      background: var(--ft-claret);
      transform: translateY(-1px);
    }}

    .topic-text {{
      word-break: keep-all;
    }}

    /* Tile Footer */
    .tile-footer {{
      border-top: 1px solid var(--ft-rule);
      padding-top: 10px;
      margin-top: auto;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }}

    .tile-keywords {{
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
    }}

    .kw-tag {{
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 600;
      color: var(--ft-body);
      background: var(--ft-wheat);
      border: 1px solid var(--ft-wheat-dark);
      padding: 2px 7px;
      cursor: pointer;
      transition: all 0.14s ease;
    }}

    .kw-tag:hover {{
      background: var(--ft-oxford);
      border-color: var(--ft-oxford);
      color: #FFFFFF;
    }}

    .tile-source-row {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      font-family: var(--font-sans);
      font-size: 11.5px;
    }}

    .original-title {{
      color: var(--ft-muted);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      max-width: 72%;
    }}

    .watch-link {{
      color: var(--ft-claret);
      font-weight: 700;
      text-decoration: none;
      white-space: nowrap;
    }}

    .watch-link:hover {{
      text-decoration: underline;
    }}

    .empty-state {{
      text-align: center;
      padding: 64px 20px;
      border: 1px dashed var(--ft-rule);
      background: var(--ft-paper-light);
      font-family: var(--font-sans);
      color: var(--ft-muted);
    }}

    .empty-state h3 {{
      font-family: var(--font-display);
      color: var(--ft-ink);
      margin-bottom: 8px;
    }}

    /* Footer */
    .paper-footer {{
      margin-top: 56px;
      padding-top: 18px;
      border-top: 4px double var(--ft-rule-dark);
      font-family: var(--font-sans);
      font-size: 12px;
      color: var(--ft-muted);
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 10px;
    }}

    /* Responsive Breakpoints */
    @media (max-width: 1100px) {{
      .news-grid {{
        grid-template-columns: repeat(2, minmax(0, 1fr));
      }}
      .briefing-strip {{
        grid-template-columns: repeat(2, 1fr);
      }}
      .kpi-cell:nth-child(2) {{
        border-right: none;
      }}
      .kpi-cell:nth-child(1), .kpi-cell:nth-child(2) {{
        border-bottom: 1px solid var(--ft-rule);
      }}
    }}

    @media (max-width: 720px) {{
      .paper-shell {{
        padding: 0 14px 48px;
      }}
      .news-grid {{
        grid-template-columns: 1fr;
      }}
      .news-tile.is-lead {{
        grid-column: span 1;
      }}
      .controls-panel {{
        position: static;
      }}
      .search-input {{
        width: 100%;
      }}
      .briefing-strip {{
        grid-template-columns: 1fr;
      }}
      .kpi-cell {{
        border-right: none;
        border-bottom: 1px solid var(--ft-rule);
      }}
    }}

    @media print {{
      .edition-switcher, .top-bar, .controls-panel {{
        display: none !important;
      }}
      body {{
        background: #FFFFFF;
      }}
      .news-tile {{
        break-inside: avoid;
        box-shadow: none;
      }}
    }}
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
          <a class="edition-switcher-link active" href="weekly-youtube-curation.html" aria-current="page">경제 · 지정학 채널 브리프</a>
          <a class="edition-switcher-link" href="weekly_youtube_curation_agent.html">경제 · 지정학 · AI 산업 큐레이션 브리프</a>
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
      <div class="ticker-group">
        <span class="badge-live">WEEKLY EDITION</span>
        <span>YouTube Research Monitoring Algorithm · Gemini AI Editorial Desk</span>
      </div>
      <div class="ticker-group">
        <span>발행일시: {generated_str}</span>
        <span>|</span>
        <span>최근 {days}일간 모니터링 리포트</span>
      </div>
    </div>
  </div>

  <div class="paper-shell">
    <header class="masthead">
      <div class="masthead-super">Global Markets · Geopolitics · Trade Intelligence</div>
      <h1 class="masthead-title">THE WEEKLY BRIEFING</h1>
      <div class="masthead-subtitle">글로벌 주요 연구기관·투자은행 유튜브 주간 신문 대시보드</div>
      <div class="masthead-meta">
        <div><strong>발행 호수:</strong> Vol. {iso_year} · Issue #{issue_number:02d} (ISO {iso_year}-W{issue_number:02d} · {issue_number}주차)</div>
        <div><strong>대상 기간:</strong> {date_range_str}</div>
        <div><strong>수록 기사:</strong> 총 {len(serialized)}편 · {len(inst_counts)}개 기관</div>
      </div>
    </header>

    <section class="briefing-strip" id="briefingStrip">
      <div class="kpi-cell">
        <div class="kpi-label">이번 주 수록 기사</div>
        <div class="kpi-value">{len(serialized)}건</div>
        <div class="kpi-sub">최근 {days}일간 신규 업로드 분석</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-label">모니터링 기관</div>
        <div class="kpi-value">{len(inst_counts)}개 기관</div>
        <div class="kpi-sub">글로벌 IB · 싱크탱크 · 리서치</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-label">핵심 트렌드 키워드</div>
        <div class="kpi-value" style="font-size: 15px; line-height: 1.45; margin-top: 2px;">{" · ".join(top_keywords[:3]) if top_keywords else "-"}</div>
        <div class="kpi-sub">{" · ".join(top_keywords[3:6]) if len(top_keywords) > 3 else "키워드별 타일 분류 지원"}</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-label">타임스탬프 바로가기</div>
        <div class="kpi-value">{sum(len(a["key_topics"]) for a in serialized)}개 구간</div>
        <div class="kpi-sub">클릭 시 유튜브 해당 시점 즉시 재생</div>
      </div>
    </section>

    <nav class="controls-panel" aria-label="대시보드 분류 및 필터">
      <div class="controls-row-top">
        <div class="view-switcher" role="tablist" aria-label="보기 모드">
          <button class="view-btn active" data-view="grid" role="tab">📰 전체 타일</button>
          <button class="view-btn" data-view="institution" role="tab">🏛️ 기관별 분류</button>
          <button class="view-btn" data-view="keyword" role="tab">🏷️ 키워드별 분류</button>
        </div>

        <div class="section-tabs" role="tablist" aria-label="에이전트 섹션">
          <button class="section-tab active" data-agent="all">전체 섹션</button>
          <button class="section-tab" data-agent="economy">거시경제·금융시장</button>
          <button class="section-tab" data-agent="geopolitics_trade">국제통상·지정학</button>
        </div>

        <div class="search-tools">
          <input type="search" id="searchInput" class="search-input" placeholder="제목, 요약, 기관, 키워드 검색..." />
          <button type="button" id="toggleThumbBtn" class="toggle-thumb-btn">🖼️ 썸네일</button>
          <button type="button" id="resetBtn" class="reset-btn">초기화</button>
        </div>
      </div>

      <div class="filter-group">
        <div class="filter-group-label">기관별</div>
        <div class="chip-strip" id="institutionChips"></div>
      </div>

      <div class="filter-group">
        <div class="filter-group-label">키워드</div>
        <div class="chip-strip" id="keywordChips"></div>
      </div>
    </nav>

    <div class="active-status-bar">
      <div id="statusSummary">전체 기사를 표시하고 있습니다.</div>
      <div>타임스탬프(예: <span style="font-family: monospace; color: var(--ft-oxford); font-weight: 700;">▶ 02:15</span>)를 클릭하면 해당 구간부터 영상이 재생됩니다.</div>
    </div>

    <main id="newspaperContent"></main>

    <footer class="paper-footer">
      <div><strong>THE WEEKLY BRIEFING</strong> — Powered by YouTube Monitoring Personal Agent &amp; Gemini API</div>
      <div>Financial Times-inspired Editorial Layout · Generated locally on {generated_str}</div>
    </footer>
  </div>

  <script>
    const ARTICLES = {articles_json};
    const META = {meta_json};

    const state = {{
      view: 'grid',         // 'grid' | 'institution' | 'keyword'
      agent: 'all',         // 'all' | 'economy' | 'geopolitics_trade'
      institution: null,    // string | null
      keyword: null,        // string | null
      query: '',
      showThumbs: false
    }};

    function escapeHtml(str) {{
      return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }}

    function getFilteredArticles() {{
      const q = state.query.trim().toLowerCase();
      return ARTICLES.filter(art => {{
        if (state.agent !== 'all' && art.agent_id !== state.agent) return false;
        if (state.institution && art.institution !== state.institution) return false;
        if (state.keyword && !art.keywords.includes(state.keyword)) return false;
        if (q) {{
          const haystack = [
            art.headline,
            art.subheadline,
            art.executive_summary,
            art.institution,
            art.original_title,
            art.category,
            ...art.keywords,
            ...art.key_topics.map(t => t.topic)
          ].join(' ').toLowerCase();
          if (!haystack.includes(q)) return false;
        }}
        return true;
      }});
    }}

    function buildFilterChips() {{
      const econPool = ARTICLES.filter(a => a.agent_id === 'economy');
      const geoPool = ARTICLES.filter(a => a.agent_id !== 'economy');
      const basePool = state.agent === 'all'
        ? ARTICLES
        : (state.agent === 'economy' ? econPool : geoPool);

      const countInst = list => {{
        const m = new Map();
        list.forEach(a => m.set(a.institution, (m.get(a.institution) || 0) + 1));
        return [...m.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
      }};

      const countKw = list => {{
        const m = new Map();
        list.forEach(a => a.keywords.forEach(k => m.set(k, (m.get(k) || 0) + 1)));
        return [...m.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
      }};

      const renderInstBtns = entries => entries.map(([inst, count]) => {{
        const activeClass = state.institution === inst ? 'active-inst' : '';
        return `<button type="button" class="chip ${{activeClass}}" data-inst="${{escapeHtml(inst)}}">${{escapeHtml(inst)}} <span class="chip-count">${{count}}</span></button>`;
      }}).join('');

      const renderKwBtns = entries => entries.map(([kw, count]) => {{
        const activeClass = state.keyword === kw ? 'active-kw' : '';
        return `<button type="button" class="chip ${{activeClass}}" data-kw="${{escapeHtml(kw)}}">#${{escapeHtml(kw)}} <span class="chip-count">${{count}}</span></button>`;
      }}).join('');

      const instContainer = document.getElementById('institutionChips');
      const allInstActive = state.institution === null ? 'active-inst' : '';
      const allInstChip = `<button type="button" class="chip ${{allInstActive}}" data-inst="">전체보기 <span class="chip-count">${{basePool.length}}</span></button>`;

      if (state.agent === 'all') {{
        instContainer.innerHTML =
          `<div class="chip-subrow">${{allInstChip}}<span class="chip-domain-badge econ">금융</span>${{renderInstBtns(countInst(econPool))}}</div>` +
          `<div class="chip-subrow"><span class="chip-domain-badge geo">국제통상/지정학</span>${{renderInstBtns(countInst(geoPool))}}</div>`;
      }} else {{
        const badge = state.agent === 'economy'
          ? '<span class="chip-domain-badge econ">금융</span>'
          : '<span class="chip-domain-badge geo">국제통상/지정학</span>';
        instContainer.innerHTML = `<div class="chip-subrow">${{allInstChip}}${{badge}}${{renderInstBtns(countInst(basePool))}}</div>`;
      }}

      const kwContainer = document.getElementById('keywordChips');
      const allKwActive = state.keyword === null ? 'active-kw' : '';
      const allKwChip = `<button type="button" class="chip ${{allKwActive}}" data-kw="">전체보기 <span class="chip-count">${{basePool.length}}</span></button>`;

      if (state.agent === 'all') {{
        kwContainer.innerHTML =
          `<div class="chip-subrow">${{allKwChip}}<span class="chip-domain-badge econ">금융</span>${{renderKwBtns(countKw(econPool))}}</div>` +
          `<div class="chip-subrow"><span class="chip-domain-badge geo">국제통상/지정학</span>${{renderKwBtns(countKw(geoPool))}}</div>`;
      }} else {{
        const badge = state.agent === 'economy'
          ? '<span class="chip-domain-badge econ">금융</span>'
          : '<span class="chip-domain-badge geo">국제통상/지정학</span>';
        kwContainer.innerHTML = `<div class="chip-subrow">${{allKwChip}}${{badge}}${{renderKwBtns(countKw(basePool))}}</div>`;
      }}
    }}

    function renderTile(art, isLead = false) {{
      const agentClass = art.agent_id === 'economy' ? 'agent-economy' : 'agent-geopolitics';
      const leadClass = isLead ? 'is-lead' : '';

      const topicsHtml = art.key_topics.map(t => `
        <li class="topic-item">
          <a class="ts-link" href="${{escapeHtml(t.url)}}" target="_blank" rel="noopener noreferrer" title="유튜브 ${{escapeHtml(t.timestamp)}} 구간으로 이동">▶ ${{escapeHtml(t.timestamp)}}</a>
          <span class="topic-text">${{escapeHtml(t.topic)}}</span>
        </li>
      `).join('');

      const kwHtml = art.keywords.map(k => `
        <button type="button" class="kw-tag" data-kw-tag="${{escapeHtml(k)}}">#${{escapeHtml(k)}}</button>
      `).join('');

      return `
        <article class="news-tile ${{agentClass}} ${{leadClass}}">
          <div class="tile-meta">
            <div class="tile-kicker-wrap">
              <span class="tile-institution" data-inst-click="${{escapeHtml(art.institution)}}" title="이 기관 기사만 보기">${{escapeHtml(art.institution)}}</span>
              <span class="tile-category">${{escapeHtml(art.category)}}</span>
            </div>
            <time class="tile-date" datetime="${{escapeHtml(art.published_iso)}}" title="${{escapeHtml(art.published_full)}}">${{escapeHtml(art.published_date)}}</time>
          </div>

          <div class="tile-thumb-wrap">
            <a href="${{escapeHtml(art.url)}}" target="_blank" rel="noopener noreferrer">
              <img src="${{escapeHtml(art.thumbnail)}}" alt="${{escapeHtml(art.original_title)}}" loading="lazy" />
            </a>
          </div>

          <h3 class="tile-headline">
            <a href="${{escapeHtml(art.url)}}" target="_blank" rel="noopener noreferrer">${{escapeHtml(art.headline)}}</a>
          </h3>

          <p class="tile-subheadline">${{escapeHtml(art.subheadline)}}</p>
          <p class="tile-summary">${{escapeHtml(art.executive_summary)}}</p>

          <div class="topics-box">
            <div class="topics-heading">
              <span>주요 내용 · 타임스탬프 바로가기</span>
              <span>${{art.key_topics.length}}개 구간</span>
            </div>
            <ul class="topic-list">
              ${{topicsHtml}}
            </ul>
          </div>

          <div class="tile-footer">
            <div class="tile-keywords">${{kwHtml}}</div>
            <div class="tile-source-row">
              <span class="original-title" title="${{escapeHtml(art.original_title)}}">원제: ${{escapeHtml(art.original_title)}}</span>
              <a class="watch-link" href="${{escapeHtml(art.url)}}" target="_blank" rel="noopener noreferrer">영상 보기 ↗</a>
            </div>
          </div>
        </article>
      `;
    }}

    function render() {{
      buildFilterChips();
      const filtered = getFilteredArticles();
      const container = document.getElementById('newspaperContent');
      const statusEl = document.getElementById('statusSummary');

      // Status text
      const filtersDesc = [];
      if (state.agent === 'economy') filtersDesc.push('거시경제·금융시장');
      if (state.agent === 'geopolitics_trade') filtersDesc.push('국제통상·지정학');
      if (state.institution) filtersDesc.push(`기관: ${{state.institution}}`);
      if (state.keyword) filtersDesc.push(`키워드: #${{state.keyword}}`);
      if (state.query.trim()) filtersDesc.push(`검색: "${{state.query.trim()}}"`);

      const filterText = filtersDesc.length ? ` (${{filtersDesc.join(' · ')}})` : '';
      statusEl.innerHTML = `총 <strong>${{filtered.length}}편</strong>의 기사 표시 중${{escapeHtml(filterText)}}`;

      if (filtered.length === 0) {{
        container.innerHTML = `
          <div class="empty-state">
            <h3>조건에 일치하는 기사가 없습니다</h3>
            <p>선택한 기관·키워드 필터나 검색어를 초기화해 보세요.</p>
          </div>
        `;
        return;
      }}

      if (state.view === 'grid') {{
        const useLead = filtered.length >= 3 && !state.institution && !state.keyword && !state.query.trim();
        const tilesHtml = filtered.map((art, idx) => renderTile(art, useLead && idx === 0)).join('');
        container.innerHTML = `<div class="news-grid">${{tilesHtml}}</div>`;
      }} else if (state.view === 'institution') {{
        const groups = new Map();
        filtered.forEach(art => {{
          if (!groups.has(art.institution)) groups.set(art.institution, []);
          groups.get(art.institution).push(art);
        }});
        const sortedGroups = [...groups.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
        container.innerHTML = sortedGroups.map(([inst, list]) => `
          <section class="group-section">
            <div class="group-header">
              <h2 class="group-title">
                <span class="group-kicker">INSTITUTION</span>
                ${{escapeHtml(inst)}}
              </h2>
              <span class="group-count">${{list.length}}편의 브리핑</span>
            </div>
            <div class="news-grid">
              ${{list.map(art => renderTile(art, false)).join('')}}
            </div>
          </section>
        `).join('');
      }} else if (state.view === 'keyword') {{
        const groups = new Map();
        filtered.forEach(art => {{
          const kws = art.keywords.length ? art.keywords : ['기타'];
          kws.forEach(k => {{
            if (state.keyword && k !== state.keyword) return;
            if (!groups.has(k)) groups.set(k, []);
            groups.get(k).push(art);
          }});
        }});
        const sortedGroups = [...groups.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
        container.innerHTML = sortedGroups.map(([kw, list]) => `
          <section class="group-section">
            <div class="group-header">
              <h2 class="group-title">
                <span class="group-kicker">KEYWORD</span>
                #${{escapeHtml(kw)}}
              </h2>
              <span class="group-count">${{list.length}}편의 관련 기사</span>
            </div>
            <div class="news-grid">
              ${{list.map(art => renderTile(art, false)).join('')}}
            </div>
          </section>
        `).join('');
      }}
    }}

    // Event bindings
    document.querySelectorAll('.view-btn').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('.view-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        state.view = btn.dataset.view;
        render();
      }});
    }});

    document.querySelectorAll('.section-tab').forEach(tab => {{
      tab.addEventListener('click', () => {{
        document.querySelectorAll('.section-tab').forEach(t => t.classList.remove('active'));
        tab.classList.add('active');
        state.agent = tab.dataset.agent;
        state.institution = null;
        render();
      }});
    }});

    document.getElementById('institutionChips').addEventListener('click', e => {{
      const btn = e.target.closest('[data-inst]');
      if (!btn) return;
      const val = btn.dataset.inst;
      state.institution = !val || state.institution === val ? null : val;
      render();
    }});

    document.getElementById('keywordChips').addEventListener('click', e => {{
      const btn = e.target.closest('[data-kw]');
      if (!btn) return;
      const val = btn.dataset.kw;
      state.keyword = !val || state.keyword === val ? null : val;
      render();
    }});

    document.getElementById('newspaperContent').addEventListener('click', e => {{
      const kwBtn = e.target.closest('[data-kw-tag]');
      if (kwBtn) {{
        const val = kwBtn.dataset.kwTag;
        state.keyword = state.keyword === val ? null : val;
        render();
        window.scrollTo({{ top: 180, behavior: 'smooth' }});
        return;
      }}
      const instEl = e.target.closest('[data-inst-click]');
      if (instEl) {{
        const val = instEl.dataset.instClick;
        state.institution = state.institution === val ? null : val;
        render();
        window.scrollTo({{ top: 180, behavior: 'smooth' }});
      }}
    }});

    document.getElementById('searchInput').addEventListener('input', e => {{
      state.query = e.target.value;
      render();
    }});

    document.getElementById('toggleThumbBtn').addEventListener('click', e => {{
      state.showThumbs = !state.showThumbs;
      document.body.classList.toggle('show-thumbs', state.showThumbs);
      e.currentTarget.classList.toggle('active', state.showThumbs);
    }});

    document.getElementById('resetBtn').addEventListener('click', () => {{
      state.agent = 'all';
      state.institution = null;
      state.keyword = null;
      state.query = '';
      document.getElementById('searchInput').value = '';
      document.querySelectorAll('.section-tab').forEach(t => {{
        t.classList.toggle('active', t.dataset.agent === 'all');
      }});
      render();
    }});

    // Initial render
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
      var fsTarget = document.querySelector('.paper-shell');
      var FS_MIN = 80, FS_MAX = 150, FS_STEP = 10, currentFs = 100;
      try {{
        var savedFs = parseInt(localStorage.getItem('yc_font_scale') || '100', 10);
        if (!isNaN(savedFs) && savedFs >= FS_MIN && savedFs <= FS_MAX) currentFs = savedFs;
      }} catch (e) {{}}
      function applyFontScale(pct) {{
        currentFs = Math.max(FS_MIN, Math.min(FS_MAX, Math.round(pct / FS_STEP) * FS_STEP));
        if (fsTarget) fsTarget.style.zoom = (currentFs === 100) ? '' : (currentFs / 100).toFixed(2);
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


def write_weekly_newspaper_html(
    articles: list[NewspaperArticleRecord],
    output_path: str | Path,
    days: int = 7,
) -> Path:
    """Render and write the standalone HTML dashboard to disk."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    html_text = render_weekly_newspaper_html(articles=articles, days=days)
    out.write_text(html_text, encoding="utf-8")
    return out
