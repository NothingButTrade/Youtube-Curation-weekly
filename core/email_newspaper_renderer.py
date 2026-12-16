"""Zero-JS, inline-styled, email-safe standalone FT Weekly Newspaper HTML renderer.

Designed to render identically when:
1. Sent directly as an HTML email body (Outlook, Gmail, Apple Mail, Naver Mail)
2. Attached to an email and opened offline on any local PC or mobile device
"""

from __future__ import annotations

import html
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.newspaper_summarizer import (
    NewspaperArticleRecord,
    normalize_timestamp,
    timestamp_to_seconds,
)

KST = timezone(timedelta(hours=9))

FONT_DISPLAY = "Georgia, 'Times New Roman', 'Batang', 'Malgun Gothic', serif"
FONT_SERIF = "'Noto Serif KR', Georgia, 'Batang', 'Malgun Gothic', serif"
FONT_SANS = "'Malgun Gothic', 'Apple SD Gothic Neo', -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif"


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9가-힣]+", "-", text.strip()).strip("-").lower()
    return slug or "section"


def _esc(val: str) -> str:
    return html.escape(val or "", quote=True)


def _render_tile_td(art: NewspaperArticleRecord) -> str:
    """Render a single email-safe FT news tile inside a <td> cell."""
    is_econ = art.agent_id == "economy"
    accent_color = "#0D7680" if is_econ else "#990F3D"
    pub_kst = art.published_at.astimezone(KST)
    pub_date = pub_kst.strftime("%Y.%m.%d")

    topic_rows: list[str] = []
    for t in art.key_topics:
        sec = timestamp_to_seconds(t.timestamp)
        ts_label = normalize_timestamp(t.timestamp)
        ts_url = f"https://www.youtube.com/watch?v={_esc(art.video_id)}&amp;t={sec}s"
        topic_rows.append(
            f'<tr>'
            f'<td valign="top" style="padding:3px 8px 5px 0; width:68px; white-space:nowrap;">'
            f'<a href="{ts_url}" target="_blank" rel="noopener noreferrer" '
            f'style="display:inline-block; background-color:#0D7680; color:#FFFFFF; '
            f'font-family:Consolas, \'Courier New\', monospace; font-size:11px; font-weight:700; '
            f'text-decoration:none; padding:2px 6px; border-radius:2px;">&#9654; {_esc(ts_label)}</a>'
            f'</td>'
            f'<td valign="top" style="padding:3px 0 5px 0; font-family:{FONT_SANS}; '
            f'font-size:12.5px; line-height:1.48; color:#33302E; word-break:keep-all;">'
            f'{_esc(t.topic)}'
            f'</td>'
            f'</tr>'
        )
    topics_table = "\n".join(topic_rows)

    kw_badges = " ".join(
        f'<a href="#kw-{_slugify(kw)}" '
        f'style="display:inline-block; background-color:#F2DFCE; border:1px solid #E2CDB8; '
        f'color:#33302E; font-family:{FONT_SANS}; font-size:11px; font-weight:600; '
        f'text-decoration:none; padding:2px 7px; margin:0 4px 4px 0;">#{_esc(kw)}</a>'
        for kw in art.keywords
    )

    return f"""
    <td class="tile-col" valign="top" width="50%" style="padding:8px;">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
             style="background-color:#FFF8F2; border:1px solid #CCC1B7; border-top:3px solid {accent_color};">
        <tr>
          <td style="padding:16px 18px 14px 18px;">
            <!-- Meta Row -->
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:8px;">
              <tr>
                <td valign="middle" style="font-family:{FONT_SANS}; font-size:11px; font-weight:700; letter-spacing:0.04em; text-transform:uppercase; color:{accent_color};">
                  {_esc(art.institution)}
                  <span style="display:inline-block; background-color:#F2DFCE; color:#66605C; font-weight:600; font-size:10.5px; padding:1px 6px; margin-left:6px; text-transform:none;">{_esc(art.category)}</span>
                </td>
                <td valign="middle" align="right" style="font-family:{FONT_SANS}; font-size:11px; color:#66605C; white-space:nowrap;">
                  {pub_date}
                </td>
              </tr>
            </table>

            <!-- Headline -->
            <div style="font-family:{FONT_DISPLAY}; font-size:18px; font-weight:700; line-height:1.38; color:#1A1816; margin:0 0 6px 0; word-break:keep-all;">
              <a href="{_esc(art.url)}" target="_blank" rel="noopener noreferrer" style="color:#1A1816; text-decoration:none;">{_esc(art.headline)}</a>
            </div>

            <!-- Subheadline -->
            <div style="font-family:{FONT_SERIF}; font-size:13px; font-weight:600; line-height:1.5; color:#66605C; padding-bottom:9px; margin-bottom:10px; border-bottom:1px dotted #CCC1B7; word-break:keep-all;">
              {_esc(art.subheadline)}
            </div>

            <!-- Executive Summary -->
            <div style="font-family:{FONT_SERIF}; font-size:13.5px; line-height:1.68; color:#33302E; margin-bottom:13px; word-break:keep-all;">
              {_esc(art.executive_summary)}
            </div>

            <!-- Timestamped Topics Box -->
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
                   style="background-color:#F7EAE0; border-left:3px solid #0D7680; margin-bottom:12px;">
              <tr>
                <td style="padding:9px 11px 7px 11px;">
                  <div style="font-family:{FONT_SANS}; font-size:10.5px; font-weight:700; letter-spacing:0.05em; color:#66605C; margin-bottom:6px;">
                    주요 내용 · 타임스탬프 바로가기 ({len(art.key_topics)}개 구간)
                  </div>
                  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                    {topics_table}
                  </table>
                </td>
              </tr>
            </table>

            <!-- Keywords -->
            <div style="margin-bottom:9px; line-height:1.6;">
              {kw_badges}
            </div>

            <!-- Footer Row -->
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
                   style="border-top:1px solid #DDD2C8; padding-top:8px;">
              <tr>
                <td valign="middle" style="padding-top:8px; font-family:{FONT_SANS}; font-size:11px; color:#66605C;">
                  원제: {_esc(art.original_title[:68])}{"…" if len(art.original_title) > 68 else ""}
                </td>
                <td valign="middle" align="right" style="padding-top:8px; white-space:nowrap;">
                  <a href="{_esc(art.url)}" target="_blank" rel="noopener noreferrer"
                     style="font-family:{FONT_SANS}; font-size:11.5px; font-weight:700; color:#990F3D; text-decoration:none;">
                    영상 보기 &#8599;
                  </a>
                </td>
              </tr>
            </table>
          </td>
        </tr>
      </table>
    </td>
    """


def _render_two_col_grid(articles: list[NewspaperArticleRecord]) -> str:
    """Render a list of articles into an email-safe 2-column HTML table grid."""
    rows: list[str] = []
    for i in range(0, len(articles), 2):
        left = _render_tile_td(articles[i])
        if i + 1 < len(articles):
            right = _render_tile_td(articles[i + 1])
        else:
            right = '<td class="tile-col" valign="top" width="50%" style="padding:8px;">&nbsp;</td>'
        rows.append(f"<tr>{left}{right}</tr>")
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="border-collapse:collapse;">'
        + "\n".join(rows)
        + "</table>"
    )


def render_email_standalone_html(
    articles: list[NewspaperArticleRecord],
    days: int = 7,
    generated_at: datetime | None = None,
) -> str:
    """Render a 100% self-contained, zero-JS, email-safe FT Weekly Newspaper HTML."""
    now_kst = (generated_at or datetime.now(timezone.utc)).astimezone(KST)
    start_kst = now_kst - timedelta(days=days)

    iso_year, iso_week, _ = now_kst.isocalendar()
    date_range_str = f"{start_kst.strftime('%Y년 %m월 %d일')} — {now_kst.strftime('%Y년 %m월 %d일')}"
    generated_str = now_kst.strftime("%Y.%m.%d %H:%M KST")

    sorted_articles = sorted(articles, key=lambda a: a.published_at, reverse=True)
    inst_counts = Counter(a.institution for a in sorted_articles)
    kw_counts = Counter(kw for a in sorted_articles for kw in a.keywords)
    top_keywords = [kw for kw, _ in kw_counts.most_common(6)]
    total_topics = sum(len(a.key_topics) for a in sorted_articles)

    # Group by Agent Section -> Institution
    econ_articles = [a for a in sorted_articles if a.agent_id == "economy"]
    geo_articles = [a for a in sorted_articles if a.agent_id != "economy"]

    def _build_section_html(
        section_id: str,
        kicker: str,
        title: str,
        accent: str,
        section_articles: list[NewspaperArticleRecord],
    ) -> str:
        if not section_articles:
            return ""
        by_inst: dict[str, list[NewspaperArticleRecord]] = defaultdict(list)
        for art in section_articles:
            by_inst[art.institution].append(art)

        ordered_insts = sorted(
            by_inst.items(),
            key=lambda kv: (-len(kv[1]), kv[0]),
        )

        inst_blocks: list[str] = []
        for inst_name, inst_list in ordered_insts:
            inst_slug = _slugify(inst_name)
            inst_blocks.append(
                f"""
                <a name="inst-{inst_slug}" id="inst-{inst_slug}"></a>
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:22px 0 8px 0;">
                  <tr>
                    <td style="border-top:2px solid #1A1816; border-bottom:1px solid #CCC1B7; padding:8px 8px 7px 8px;">
                      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                        <tr>
                          <td style="font-family:{FONT_DISPLAY}; font-size:19px; font-weight:700; color:#1A1816;">
                            <span style="font-family:{FONT_SANS}; font-size:10.5px; font-weight:700; letter-spacing:0.08em; color:{accent}; text-transform:uppercase; margin-right:8px;">INSTITUTION</span>
                            {_esc(inst_name)}
                          </td>
                          <td align="right" style="font-family:{FONT_SANS}; font-size:12px; font-weight:600; color:#66605C; white-space:nowrap;">
                            {len(inst_list)}편 &nbsp;|&nbsp; <a href="#top" style="color:#0D7680; text-decoration:none;">맨 위로 &#8593;</a>
                          </td>
                        </tr>
                      </table>
                    </td>
                  </tr>
                </table>
                {_render_two_col_grid(inst_list)}
                """
            )

        return f"""
        <a name="sec-{section_id}" id="sec-{section_id}"></a>
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:28px 0 10px 0;">
          <tr>
            <td style="background-color:#F2DFCE; border-top:4px solid {accent}; border-bottom:1px solid #CCC1B7; padding:12px 16px;">
              <div style="font-family:{FONT_SANS}; font-size:11px; font-weight:700; letter-spacing:0.12em; text-transform:uppercase; color:{accent}; margin-bottom:2px;">
                {_esc(kicker)}
              </div>
              <div style="font-family:{FONT_DISPLAY}; font-size:22px; font-weight:700; color:#1A1816;">
                {_esc(title)} <span style="font-family:{FONT_SANS}; font-size:13px; font-weight:600; color:#66605C;">({len(section_articles)}편 · {len(ordered_insts)}개 기관)</span>
              </div>
            </td>
          </tr>
        </table>
        {"".join(inst_blocks)}
        """

    # Build Institution Quick Jump Links grouped by 금융 vs 국제통상/지정학
    econ_inst_counts = Counter(a.institution for a in econ_articles)
    geo_inst_counts = Counter(a.institution for a in geo_articles)

    inst_all_link = (
        f'<a href="#sec-economy" '
        f'style="display:inline-block; background-color:#1A1816; border:1px solid #1A1816; '
        f'color:#FFF1E5; font-family:{FONT_SANS}; font-size:12px; font-weight:700; '
        f'text-decoration:none; padding:4px 10px; margin:0 6px 6px 0;">'
        f'전체보기 <span style="color:#F2DFCE; font-weight:600;">({len(sorted_articles)})</span></a>'
    )
    econ_inst_links = " ".join(
        f'<a href="#inst-{_slugify(inst)}" '
        f'style="display:inline-block; background-color:#FFF8F2; border:1px solid #B7D8DC; '
        f'color:#1A1816; font-family:{FONT_SANS}; font-size:12px; font-weight:600; '
        f'text-decoration:none; padding:3px 9px; margin:0 5px 5px 0;">'
        f'{_esc(inst)} <span style="color:#0D7680; font-weight:700;">({cnt})</span></a>'
        for inst, cnt in econ_inst_counts.most_common()
    )
    geo_inst_links = " ".join(
        f'<a href="#inst-{_slugify(inst)}" '
        f'style="display:inline-block; background-color:#FFF8F2; border:1px solid #DFC2CB; '
        f'color:#1A1816; font-family:{FONT_SANS}; font-size:12px; font-weight:600; '
        f'text-decoration:none; padding:3px 9px; margin:0 5px 5px 0;">'
        f'{_esc(inst)} <span style="color:#990F3D; font-weight:700;">({cnt})</span></a>'
        for inst, cnt in geo_inst_counts.most_common()
    )

    # Build Keyword Cross-Reference Directory (Zero-JS Keyword Classification Section)
    by_kw: dict[str, list[NewspaperArticleRecord]] = defaultdict(list)
    for art in sorted_articles:
        for kw in art.keywords:
            by_kw[kw].append(art)

    # Build Keyword Quick Jump Links grouped by 금융 vs 국제통상/지정학
    econ_kw_counts = Counter(kw for a in econ_articles for kw in a.keywords)
    geo_kw_counts = Counter(kw for a in geo_articles for kw in a.keywords)

    kw_all_link = (
        f'<a href="#sec-keywords" '
        f'style="display:inline-block; background-color:#0D7680; border:1px solid #0D7680; '
        f'color:#FFFFFF; font-family:{FONT_SANS}; font-size:12px; font-weight:700; '
        f'text-decoration:none; padding:4px 10px; margin:0 6px 6px 0;">'
        f'전체보기 <span style="color:#D2EEF0; font-weight:600;">({len(sorted_articles)})</span></a>'
    )
    econ_kw_links = " ".join(
        f'<a href="#kw-{_slugify(kw)}" '
        f'style="display:inline-block; background-color:#FFF8F2; border:1px solid #0D7680; '
        f'color:#0D7680; font-family:{FONT_SANS}; font-size:12px; font-weight:600; '
        f'text-decoration:none; padding:3px 9px; margin:0 5px 5px 0;">'
        f'#{_esc(kw)} <span style="color:#66605C; font-weight:600;">({cnt})</span></a>'
        for kw, cnt in econ_kw_counts.most_common(12)
    )
    geo_kw_links = " ".join(
        f'<a href="#kw-{_slugify(kw)}" '
        f'style="display:inline-block; background-color:#FFF8F2; border:1px solid #990F3D; '
        f'color:#990F3D; font-family:{FONT_SANS}; font-size:12px; font-weight:600; '
        f'text-decoration:none; padding:3px 9px; margin:0 5px 5px 0;">'
        f'#{_esc(kw)} <span style="color:#66605C; font-weight:600;">({cnt})</span></a>'
        for kw, cnt in geo_kw_counts.most_common(12)
    )

    kw_index_rows: list[str] = []
    for kw, kw_articles in sorted(by_kw.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        kw_slug = _slugify(kw)
        items_li = "".join(
            f'<li style="margin:0 0 5px 0; font-family:{FONT_SANS}; font-size:12.5px; line-height:1.5; color:#33302E;">'
            f'<span style="color:#990F3D; font-weight:700;">[{_esc(a.institution)}]</span> '
            f'<a href="{_esc(a.url)}" target="_blank" rel="noopener noreferrer" '
            f'style="color:#1A1816; font-weight:600; text-decoration:none;">{_esc(a.headline)}</a> '
            f'<span style="color:#66605C; font-size:11.5px;">({a.published_at.astimezone(KST).strftime("%m.%d")})</span>'
            f'</li>'
            for a in kw_articles
        )
        kw_index_rows.append(
            f"""
            <tr>
              <td style="padding:12px 14px; border-bottom:1px solid #DDD2C8; background-color:#FFF8F2;">
                <a name="kw-{kw_slug}" id="kw-{kw_slug}"></a>
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:6px;">
                  <tr>
                    <td style="font-family:{FONT_SANS}; font-size:14px; font-weight:700; color:#0D7680;">
                      #{_esc(kw)} <span style="font-size:12px; color:#66605C; font-weight:600;">({len(kw_articles)}편)</span>
                    </td>
                    <td align="right" style="font-family:{FONT_SANS}; font-size:11.5px;">
                      <a href="#top" style="color:#66605C; text-decoration:none;">목차로 &#8593;</a>
                    </td>
                  </tr>
                </table>
                <ul style="margin:0; padding-left:18px;">
                  {items_li}
                </ul>
              </td>
            </tr>
            """
        )

    econ_section = _build_section_html(
        section_id="economy",
        kicker="SECTION I · MARKETS & MACROECONOMICS",
        title="거시경제 · 금융시장",
        accent="#0D7680",
        section_articles=econ_articles,
    )
    geo_section = _build_section_html(
        section_id="geopolitics",
        kicker="SECTION II · GEOPOLITICS & INTERNATIONAL TRADE",
        title="국제통상 · 지정학",
        accent="#990F3D",
        section_articles=geo_articles,
    )

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="X-UA-Compatible" content="IE=edge" />
  <title>THE WEEKLY BRIEFING — Vol. {iso_year} Issue #{iso_week:02d} (ISO {iso_year}-W{iso_week:02d})</title>
  <style type="text/css">
    body {{
      margin: 0;
      padding: 0;
      background-color: #FFF1E5;
      color: #33302E;
      -webkit-text-size-adjust: 100%;
      -ms-text-size-adjust: 100%;
    }}
    table {{
      border-collapse: collapse;
      mso-table-lspace: 0pt;
      mso-table-rspace: 0pt;
    }}
    a:hover {{
      text-decoration: underline !important;
    }}
    @media only screen and (max-width: 720px) {{
      .wrapper-table {{
        width: 100% !important;
      }}
      .tile-col {{
        display: block !important;
        width: 100% !important;
        box-sizing: border-box !important;
      }}
      .kpi-col {{
        display: block !important;
        width: 100% !important;
        border-right: none !important;
        border-bottom: 1px solid #CCC1B7 !important;
        box-sizing: border-box !important;
      }}
    }}
  </style>
</head>
<body style="margin:0; padding:0; background-color:#FFF1E5; color:#33302E;">
  <a name="top" id="top"></a>

  <!-- Top Utility Bar -->
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
         style="background-color:#262A33; border-bottom:2px solid #990F3D;">
    <tr>
      <td align="center" style="padding:8px 16px;">
        <table role="presentation" class="wrapper-table" width="960" cellpadding="0" cellspacing="0" border="0" style="max-width:960px; width:100%;">
          <tr>
            <td style="font-family:{FONT_SANS}; font-size:11.5px; color:#F2DFCE;">
              <span style="display:inline-block; background-color:#990F3D; color:#FFF1E5; font-weight:700; padding:2px 7px; font-size:10.5px; letter-spacing:0.08em; margin-right:8px;">WEEKLY EDITION</span>
              YouTube Research Monitoring · Standalone Email Newspaper
            </td>
            <td align="right" style="font-family:{FONT_SANS}; font-size:11.5px; color:#D9C6B6; white-space:nowrap;">
              발행일시: {generated_str}
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>

  <!-- Outer Paper Background -->
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#FFF1E5;">
    <tr>
      <td align="center" style="padding:18px 12px 48px 12px;">
        <table role="presentation" class="wrapper-table" width="960" cellpadding="0" cellspacing="0" border="0" style="max-width:960px; width:100%;">

          <!-- Masthead -->
          <tr>
            <td align="center" style="padding:14px 12px 16px 12px; border-bottom:4px double #33302E;">
              <div style="font-family:{FONT_SANS}; font-size:11px; font-weight:700; letter-spacing:0.16em; text-transform:uppercase; color:#990F3D; margin-bottom:6px;">
                Global Markets &middot; Geopolitics &middot; Trade Intelligence
              </div>
              <div style="font-family:{FONT_DISPLAY}; font-size:40px; font-weight:700; letter-spacing:0.04em; color:#1A1816; line-height:1.12; margin-bottom:6px;">
                THE WEEKLY BRIEFING
              </div>
              <div style="font-family:{FONT_SERIF}; font-size:14.5px; font-style:italic; color:#66605C; margin-bottom:14px;">
                글로벌 주요 연구기관 · 투자은행 유튜브 주간 신문 리포트
              </div>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border-top:1px solid #CCC1B7;">
                <tr>
                  <td style="padding-top:9px; font-family:{FONT_SANS}; font-size:12px; color:#33302E;">
                    <strong style="color:#1A1816;">발행 호수:</strong> Vol. {iso_year} &middot; Issue #{iso_week:02d} (ISO {iso_year}-W{iso_week:02d} &middot; {iso_week}주차)
                  </td>
                  <td align="center" style="padding-top:9px; font-family:{FONT_SANS}; font-size:12px; color:#33302E;">
                    <strong style="color:#1A1816;">대상 기간:</strong> {date_range_str}
                  </td>
                  <td align="right" style="padding-top:9px; font-family:{FONT_SANS}; font-size:12px; color:#33302E;">
                    <strong style="color:#1A1816;">수록 기사:</strong> 총 {len(sorted_articles)}편 &middot; {len(inst_counts)}개 기관
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- KPI Summary Strip -->
          <tr>
            <td style="background-color:#F2DFCE; border-bottom:1px solid #CCC1B7;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td class="kpi-col" width="25%" valign="top" style="padding:12px 14px; border-right:1px solid #CCC1B7;">
                    <div style="font-family:{FONT_SANS}; font-size:10.5px; font-weight:700; color:#66605C; margin-bottom:3px;">이번 주 수록 기사</div>
                    <div style="font-family:{FONT_DISPLAY}; font-size:20px; font-weight:700; color:#1A1816;">{len(sorted_articles)}건</div>
                    <div style="font-family:{FONT_SANS}; font-size:11px; color:#66605C;">경제 {len(econ_articles)}편 · 지정학/통상 {len(geo_articles)}편</div>
                  </td>
                  <td class="kpi-col" width="25%" valign="top" style="padding:12px 14px; border-right:1px solid #CCC1B7;">
                    <div style="font-family:{FONT_SANS}; font-size:10.5px; font-weight:700; color:#66605C; margin-bottom:3px;">모니터링 기관</div>
                    <div style="font-family:{FONT_DISPLAY}; font-size:20px; font-weight:700; color:#1A1816;">{len(inst_counts)}개 기관</div>
                    <div style="font-family:{FONT_SANS}; font-size:11px; color:#66605C;">글로벌 IB · 싱크탱크</div>
                  </td>
                  <td class="kpi-col" width="25%" valign="top" style="padding:12px 14px; border-right:1px solid #CCC1B7;">
                    <div style="font-family:{FONT_SANS}; font-size:10.5px; font-weight:700; color:#66605C; margin-bottom:3px;">핵심 트렌드 키워드</div>
                    <div style="font-family:{FONT_SANS}; font-size:13px; font-weight:700; color:#1A1816; line-height:1.45;">{" · ".join(top_keywords[:3]) if top_keywords else "-"}</div>
                    <div style="font-family:{FONT_SANS}; font-size:11px; color:#66605C;">{" · ".join(top_keywords[3:6]) if len(top_keywords) > 3 else ""}</div>
                  </td>
                  <td class="kpi-col" width="25%" valign="top" style="padding:12px 14px;">
                    <div style="font-family:{FONT_SANS}; font-size:10.5px; font-weight:700; color:#66605C; margin-bottom:3px;">타임스탬프 바로가기</div>
                    <div style="font-family:{FONT_DISPLAY}; font-size:20px; font-weight:700; color:#0D7680;">{total_topics}개 구간</div>
                    <div style="font-family:{FONT_SANS}; font-size:11px; color:#66605C;">클릭 시 유튜브 해당 시점 재생</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Quick Navigation Box (Institution & Keyword Anchors, Zero-JS) -->
          <tr>
            <td style="padding:16px 16px 12px 16px; background-color:#FAF0E6; border:1px solid #CCC1B7; border-top:none;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:10px;">
                <tr>
                  <td style="font-family:{FONT_SANS}; font-size:12px; font-weight:700; color:#1A1816;">
                    빠른 섹션 이동:
                    <a href="#sec-economy" style="color:#0D7680; text-decoration:none; margin-left:10px;">&#9656; 거시경제·금융시장 ({len(econ_articles)})</a>
                    <a href="#sec-geopolitics" style="color:#990F3D; text-decoration:none; margin-left:12px;">&#9656; 국제통상·지정학 ({len(geo_articles)})</a>
                    <a href="#sec-keywords" style="color:#1A1816; text-decoration:none; margin-left:12px;">&#9656; 키워드별 기사 색인 ({len(by_kw)})</a>
                  </td>
                </tr>
              </table>

              <!-- 기관별 바로가기 -->
              <div style="font-family:{FONT_SANS}; font-size:11.5px; font-weight:700; color:#1A1816; margin-bottom:7px; letter-spacing:0.03em;">
                &#127963; 기관별 바로가기
              </div>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
                     style="margin-bottom:14px; border-collapse:collapse;">
                <tr>
                  <td valign="top" style="padding:0 0 6px 0;" colspan="2">
                    {inst_all_link}
                  </td>
                </tr>
                <tr>
                  <td valign="top" width="112" style="padding:4px 8px 6px 0; white-space:nowrap;">
                    <span style="display:inline-block; background-color:#DCEEEF; color:#0D7680; border-left:3px solid #0D7680; font-family:{FONT_SANS}; font-size:11px; font-weight:700; padding:3px 7px;">금융</span>
                  </td>
                  <td valign="top" style="padding:2px 0 6px 0; line-height:1.5;">
                    {econ_inst_links}
                  </td>
                </tr>
                <tr>
                  <td valign="top" width="112" style="padding:4px 8px 4px 0; white-space:nowrap;">
                    <span style="display:inline-block; background-color:#F7DFE6; color:#990F3D; border-left:3px solid #990F3D; font-family:{FONT_SANS}; font-size:11px; font-weight:700; padding:3px 7px;">국제통상/지정학</span>
                  </td>
                  <td valign="top" style="padding:2px 0 4px 0; line-height:1.5;">
                    {geo_inst_links}
                  </td>
                </tr>
              </table>

              <!-- 키워드별 색인 바로가기 -->
              <div style="font-family:{FONT_SANS}; font-size:11.5px; font-weight:700; color:#1A1816; margin-bottom:7px; padding-top:10px; border-top:1px dotted #CCC1B7; letter-spacing:0.03em;">
                &#127991; 키워드별 색인 바로가기
              </div>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
                     style="border-collapse:collapse;">
                <tr>
                  <td valign="top" style="padding:0 0 6px 0;" colspan="2">
                    {kw_all_link}
                  </td>
                </tr>
                <tr>
                  <td valign="top" width="112" style="padding:4px 8px 6px 0; white-space:nowrap;">
                    <span style="display:inline-block; background-color:#DCEEEF; color:#0D7680; border-left:3px solid #0D7680; font-family:{FONT_SANS}; font-size:11px; font-weight:700; padding:3px 7px;">금융</span>
                  </td>
                  <td valign="top" style="padding:2px 0 6px 0; line-height:1.5;">
                    {econ_kw_links}
                  </td>
                </tr>
                <tr>
                  <td valign="top" width="112" style="padding:4px 8px 2px 0; white-space:nowrap;">
                    <span style="display:inline-block; background-color:#F7DFE6; color:#990F3D; border-left:3px solid #990F3D; font-family:{FONT_SANS}; font-size:11px; font-weight:700; padding:3px 7px;">국제통상/지정학</span>
                  </td>
                  <td valign="top" style="padding:2px 0 2px 0; line-height:1.5;">
                    {geo_kw_links}
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Main Newspaper Sections (Grouped by Section & Institution, 2-Column Tiles) -->
          <tr>
            <td>
              {econ_section}
              {geo_section}
            </td>
          </tr>

          <!-- Keyword Cross-Reference Index Section -->
          <tr>
            <td>
              <a name="sec-keywords" id="sec-keywords"></a>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:34px 0 12px 0;">
                <tr>
                  <td style="background-color:#F2DFCE; border-top:4px solid #1A1816; border-bottom:1px solid #CCC1B7; padding:12px 16px;">
                    <div style="font-family:{FONT_SANS}; font-size:11px; font-weight:700; letter-spacing:0.12em; text-transform:uppercase; color:#0D7680; margin-bottom:2px;">
                      SECTION III &middot; KEYWORD INDEX
                    </div>
                    <div style="font-family:{FONT_DISPLAY}; font-size:21px; font-weight:700; color:#1A1816;">
                      키워드별 주간 기사 색인 <span style="font-family:{FONT_SANS}; font-size:13px; font-weight:600; color:#66605C;">({len(by_kw)}개 키워드)</span>
                    </div>
                  </td>
                </tr>
              </table>

              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
                     style="border:1px solid #CCC1B7; border-collapse:collapse;">
                {"".join(kw_index_rows)}
              </table>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="padding-top:28px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
                     style="border-top:4px double #33302E;">
                <tr>
                  <td style="padding-top:12px; font-family:{FONT_SANS}; font-size:11.5px; color:#66605C;">
                    <strong style="color:#1A1816;">THE WEEKLY BRIEFING</strong> &mdash; Powered by YouTube Monitoring Personal Agent &amp; Gemini API
                  </td>
                  <td align="right" style="padding-top:12px; font-family:{FONT_SANS}; font-size:11.5px; color:#66605C;">
                    Zero-JS Standalone Email Edition &middot; {generated_str}
                  </td>
                </tr>
              </table>
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""


def write_email_standalone_html(
    articles: list[NewspaperArticleRecord],
    output_path: str | Path,
    days: int = 7,
) -> Path:
    """Render and save the zero-JS, email-safe standalone HTML file."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    html_text = render_email_standalone_html(articles=articles, days=days)
    out.write_text(html_text, encoding="utf-8")
    return out
