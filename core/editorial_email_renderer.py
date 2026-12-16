"""Standalone Email-Ready Financial Times-style Weekly Newspaper HTML Renderer.

Produces a 100% static, zero-JavaScript, table-based HTML document with inline CSS
that renders cleanly in Gmail, Outlook, Apple Mail, Naver Mail, and as a standalone
HTML attachment opened in any browser.
"""

from __future__ import annotations

from datetime import timedelta, timezone
from email.message import EmailMessage
from html import escape
from pathlib import Path

from core.editorial_models import CuratedArticle, EditorialEdition
from core.newspaper_summarizer import normalize_timestamp, timestamp_to_seconds

KST = timezone(timedelta(hours=9))

DROP_LABELS = {
    "unverified_source": "비권위·듣보잡 탈락",
    "duplicate": "중복 통합",
    "overlap": "주제 겹침",
    "lower_impact": "영향력 조정",
    "off_topic": "주제 부적합",
    "quota": "지면 정원",
}

FONT_SERIF = "Georgia, 'Noto Serif KR', 'Malgun Gothic', serif"
FONT_SANS = "'Apple SD Gothic Neo', 'Malgun Gothic', 'Noto Sans KR', Arial, sans-serif"


def _fmt_duration(seconds: int) -> str:
    if seconds <= 0:
        return ""
    hours, rem = divmod(seconds, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def _render_topics_html(art: CuratedArticle, limit: int = 5) -> str:
    topics = art.draft.key_topics[:limit]
    if not topics:
        return ""
    rows: list[str] = []
    for t in topics:
        sec = timestamp_to_seconds(t.timestamp)
        ts_label = normalize_timestamp(t.timestamp)
        ts_url = f"https://www.youtube.com/watch?v={art.draft.video_id}&t={sec}s"
        rows.append(
            f'<tr>'
            f'<td valign="top" style="padding:3px 8px 3px 0; white-space:nowrap; width:64px;">'
            f'<a href="{escape(ts_url)}" target="_blank" style="display:inline-block; '
            f'font-family:Consolas, monospace; font-size:11px; font-weight:700; '
            f'color:#0D7680; background-color:#DCEEEF; border:1px solid #B5D7DA; '
            f'padding:2px 6px; text-decoration:none;">&#9654; {escape(ts_label)}</a>'
            f'</td>'
            f'<td valign="top" style="padding:3px 0; font-family:{FONT_SANS}; '
            f'font-size:12.5px; line-height:1.5; color:#33302E;">{escape(t.topic)}</td>'
            f'</tr>'
        )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'border="0" style="margin-top:8px;">'
        + "".join(rows)
        + "</table>"
    )


def _render_article_card_email(art: CuratedArticle, is_lead: bool = False) -> str:
    d = art.draft
    pub_date = d.published_at.astimezone(KST).strftime("%Y.%m.%d")
    dur = _fmt_duration(d.duration_seconds)
    thumb_url = f"https://i.ytimg.com/vi/{d.video_id}/hqdefault.jpg"
    speaker = art.speaker_or_institution or d.channel_name
    accent = art.final_accent_color or "#990F3D"

    placement_label = (
        "1면 톱기사 · LEAD STORY"
        if is_lead
        else ("1면 주요기사" if art.placement == "front_highlight" else f"#{art.section_rank}")
    )
    headline_size = "22px" if is_lead else "17px"
    border_top = f"4px solid {accent}" if is_lead else f"2px solid {accent}"

    reassigned_html = ""
    if art.reassigned_from_section:
        reassigned_html = (
            f' <span style="display:inline-block; background-color:#EFE3C8; '
            f'color:#6B4D0F; border:1px solid #D4B97B; font-family:{FONT_SANS}; '
            f'font-size:10.5px; font-weight:700; padding:2px 6px;">'
            f'재배치 ← {escape(art.reassigned_from_section)}</span>'
        )

    takeaway_html = ""
    if d.key_takeaway:
        takeaway_html = (
            f'<div style="margin-top:10px; padding:8px 11px; background-color:#F2DFCE; '
            f'border-left:3px solid #0D7680; font-family:{FONT_SANS}; font-size:12.5px; '
            f'line-height:1.55; color:#1A1816;">'
            f'<strong>핵심 시사점:</strong> {escape(d.key_takeaway)}</div>'
        )

    editor_note_html = ""
    if art.editor_note:
        editor_note_html = (
            f'<div style="margin-top:8px; padding:8px 11px; background-color:#F7DFE6; '
            f'border-left:3px solid #990F3D; font-family:{FONT_SANS}; font-size:12px; '
            f'line-height:1.55; color:#4A0D22;">'
            f'<strong>편집장 한줄평:</strong> {escape(art.editor_note)}</div>'
        )

    topics_html = _render_topics_html(art, limit=5 if is_lead else 4)

    kw_chips = "".join(
        f'<span style="display:inline-block; margin:2px 4px 2px 0; padding:2px 7px; '
        f'background-color:#F2DFCE; border:1px solid #E6D0BC; font-family:{FONT_SANS}; '
        f'font-size:10.5px; color:#33302E;">#{escape(k)}</span>'
        for k in (art.cross_themes + d.keywords)[:5]
    )

    return f"""
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#FFF8F2; border:1px solid #CCC1B7; border-top:{border_top}; margin-bottom:16px;">
  <tr>
    <td style="padding:16px 18px;">
      <div style="margin-bottom:8px;">
        <span style="display:inline-block; background-color:{accent}; color:#FFF8F2; font-family:{FONT_SANS}; font-size:10.5px; font-weight:700; padding:2px 7px; letter-spacing:0.04em;">{escape(placement_label)}</span>
        <span style="display:inline-block; background-color:#262A33; color:#FFF8F2; font-family:{FONT_SANS}; font-size:10.5px; font-weight:700; padding:2px 7px; margin-left:4px;">Tier {escape(art.authority_tier)}</span>
        <span style="display:inline-block; background-color:#F2DFCE; color:#1A1816; border:1px solid #CCC1B7; font-family:{FONT_SANS}; font-size:10.5px; font-weight:700; padding:2px 7px; margin-left:4px;">편집장 {art.editor_score}점</span>
        {reassigned_html}
      </div>

      <a href="{escape(d.url)}" target="_blank" style="display:block; text-decoration:none; margin-bottom:10px;">
        <img src="{escape(thumb_url)}" alt="{escape(d.headline)}" width="600" style="display:block; width:100%; max-width:600px; height:auto; border:1px solid #CCC1B7;" />
      </a>

      <div style="font-family:{FONT_SERIF}; font-size:{headline_size}; font-weight:700; line-height:1.35; color:#1A1816; margin-bottom:5px;">
        <a href="{escape(d.url)}" target="_blank" style="color:#1A1816; text-decoration:none;">{escape(d.headline)}</a>
      </div>

      <div style="font-family:{FONT_SERIF}; font-size:13.5px; font-weight:600; line-height:1.5; color:#66605C; margin-bottom:8px;">
        {escape(d.subheadline)}
      </div>

      <div style="font-family:{FONT_SANS}; font-size:12px; color:#66605C; padding-bottom:8px; margin-bottom:10px; border-bottom:1px solid #E6D0BC;">
        <strong style="color:#1A1816;">{escape(speaker)}</strong>
        &nbsp;·&nbsp; {escape(d.channel_name)}
        &nbsp;·&nbsp; {escape(pub_date)}
        {f' &nbsp;·&nbsp; 길이 {escape(dur)}' if dur else ''}
      </div>

      <div style="font-family:{FONT_SERIF}; font-size:14px; line-height:1.7; color:#33302E;">
        {escape(d.executive_summary)}
      </div>

      {takeaway_html}
      {editor_note_html}
      {topics_html}

      <div style="margin-top:10px; padding-top:8px; border-top:1px dashed #CCC1B7;">
        {kw_chips}
        <div style="margin-top:6px; text-align:right;">
          <a href="{escape(d.url)}" target="_blank" style="font-family:{FONT_SANS}; font-size:12px; font-weight:700; color:#990F3D; text-decoration:none;">유튜브 원본 영상 보기 &rarr;</a>
        </div>
      </div>
    </td>
  </tr>
</table>
"""


def _render_highlight_row_email(art: CuratedArticle) -> str:
    d = art.draft
    speaker = art.speaker_or_institution or d.channel_name
    accent = art.final_accent_color or "#262A33"
    return f"""
<tr>
  <td style="padding:12px 14px; background-color:#FFF8F2; border:1px solid #CCC1B7; border-left:4px solid {accent};">
    <div style="margin-bottom:4px;">
      <span style="display:inline-block; background-color:{accent}; color:#FFF8F2; font-family:{FONT_SANS}; font-size:10px; font-weight:700; padding:2px 6px;">{escape(art.final_section_name)}</span>
      <span style="display:inline-block; background-color:#262A33; color:#FFF8F2; font-family:{FONT_SANS}; font-size:10px; font-weight:700; padding:2px 6px; margin-left:4px;">Tier {escape(art.authority_tier)}</span>
      <span style="font-family:{FONT_SANS}; font-size:11.5px; color:#66605C; margin-left:6px;">{escape(speaker)}</span>
    </div>
    <div style="font-family:{FONT_SERIF}; font-size:15.5px; font-weight:700; line-height:1.4; color:#1A1816; margin-bottom:4px;">
      <a href="{escape(d.url)}" target="_blank" style="color:#1A1816; text-decoration:none;">{escape(d.headline)}</a>
    </div>
    <div style="font-family:{FONT_SANS}; font-size:12.5px; line-height:1.55; color:#33302E; margin-bottom:5px;">
      {escape(d.executive_summary)}
    </div>
    {f'<div style="font-family:{FONT_SANS}; font-size:11.5px; color:#990F3D;"><strong>편집장:</strong> {escape(art.editor_note)}</div>' if art.editor_note else ''}
  </td>
</tr>
<tr><td height="10" style="font-size:1px; line-height:10px;">&nbsp;</td></tr>
"""


def render_editorial_email_html(edition: EditorialEdition) -> str:
    """Render a standalone, email-client-compatible FT-style HTML newsletter."""
    now_kst = edition.generated_at.astimezone(KST)
    start_kst = now_kst - timedelta(days=edition.days)
    _, iso_week, _ = now_kst.isocalendar()
    date_range = (
        f"{start_kst.strftime('%Y.%m.%d')} — {now_kst.strftime('%Y.%m.%d')}"
    )
    generated_str = now_kst.strftime("%Y.%m.%d %H:%M KST")

    total_discovered = sum(r.candidates_discovered for r in edition.section_reports)
    total_submitted = sum(r.candidates_selected for r in edition.section_reports)
    total_approved = sum(len(items) for items in edition.sections.values())
    unverified_dropped = sum(
        1 for x in edition.dropped_articles if x.drop_category == "unverified_source"
    )

    theme_pills = "".join(
        f'<span style="display:inline-block; margin:2px 4px 2px 0; padding:3px 8px; '
        f'background-color:#FFF1E5; border:1px solid #990F3D; font-family:{FONT_SANS}; '
        f'font-size:11px; font-weight:700; color:#990F3D;">#{escape(t)}</span>'
        for t in edition.cross_section_themes
    )

    # Quick section jump links (works in Apple Mail, Gmail web, Outlook web, and browsers)
    toc_links = " &nbsp;|&nbsp; ".join(
        f'<a href="#sec-{escape(rep.section_id)}" style="color:#1A1816; font-weight:700; text-decoration:none;">'
        f'{escape(rep.section_name)} ({len(edition.sections.get(rep.section_id, []))})</a>'
        for rep in edition.section_reports
    )

    lead_html = (
        _render_article_card_email(edition.lead_article, is_lead=True)
        if edition.lead_article
        else ""
    )

    highlights_html = ""
    if edition.front_highlights:
        highlights_html = (
            f'<div style="font-family:{FONT_SANS}; font-size:11.5px; font-weight:700; '
            f'letter-spacing:0.12em; color:#1A1816; text-transform:uppercase; '
            f'padding-bottom:6px; margin:16px 0 10px; border-bottom:2px solid #1A1816;">'
            f'FRONT PAGE HIGHLIGHTS · 이번 주 1면 주요기사</div>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
            + "".join(_render_highlight_row_email(a) for a in edition.front_highlights)
            + "</table>"
        )

    sections_blocks: list[str] = []
    for rep in edition.section_reports:
        arts = edition.sections.get(rep.section_id, [])
        cards_html = (
            "".join(_render_article_card_email(a, is_lead=False) for a in arts)
            if arts
            else (
                f'<div style="padding:16px; background-color:#FFF8F2; border:1px dashed #CCC1B7; '
                f'font-family:{FONT_SANS}; font-size:12.5px; color:#66605C; text-align:center;">'
                f'이번 주 권위 기준을 통과한 기사가 없습니다.</div>'
            )
        )
        sections_blocks.append(
            f"""
<div id="sec-{escape(rep.section_id)}" style="margin-top:26px;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border-top:4px solid {escape(rep.accent_color)}; border-bottom:1px solid #33302E; margin-bottom:10px;">
    <tr>
      <td style="padding:10px 0 8px;">
        <span style="font-family:{FONT_SERIF}; font-size:20px; font-weight:900; color:#1A1816;">{escape(rep.section_name)}</span>
        <span style="font-family:{FONT_SERIF}; font-size:11.5px; font-weight:700; letter-spacing:0.1em; color:#66605C; margin-left:8px;">{escape(rep.section_name_en)}</span>
      </td>
      <td align="right" style="padding:10px 0 8px; font-family:{FONT_SANS}; font-size:11px; color:#66605C;">
        후보 {rep.candidates_discovered} → 최종 <strong>{len(arts)}건</strong>
      </td>
    </tr>
  </table>
  <div style="background-color:#F2DFCE; border-left:4px solid {escape(rep.accent_color)}; padding:10px 13px; margin-bottom:14px; font-family:{FONT_SANS}; font-size:12.5px; line-height:1.55; color:#1A1816;">
    <strong>{escape(rep.agent_name)} 브리프:</strong> {escape(rep.desk_brief)}
  </div>
  {cards_html}
</div>
"""
        )

    dropped_rows = ""
    if edition.dropped_articles:
        items_html = "".join(
            f'<tr><td style="padding:6px 0; border-bottom:1px solid #E6D0BC; font-family:{FONT_SANS}; font-size:12px; color:#33302E;">'
            f'<span style="display:inline-block; background-color:#E6D0BC; color:#1A1816; font-size:10px; font-weight:700; padding:1px 6px; margin-right:6px;">'
            f'{escape(DROP_LABELS.get(d.drop_category, d.drop_category))}</span>'
            f'<strong>{escape(d.headline)}</strong> ({escape(d.channel_name)}) — '
            f'<span style="color:#66605C;">{escape(d.reason)}</span>'
            f'</td></tr>'
            for d in edition.dropped_articles
        )
        dropped_rows = (
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
            f'style="margin-top:24px; background-color:#FFF8F2; border:1px solid #CCC1B7; border-top:3px solid #262A33;">'
            f'<tr><td style="padding:14px 16px;">'
            f'<div style="font-family:{FONT_SANS}; font-size:11px; font-weight:700; letter-spacing:0.1em; color:#262A33; margin-bottom:6px;">'
            f'EDITORIAL BOARD AUDIT · 편집장 검수 및 보류 내역 ({len(edition.dropped_articles)}건 · 비권위 탈락 {unverified_dropped}건)</div>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{items_html}</table>'
            f'</td></tr></table>'
        )

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{escape(edition.publication_title)} — Issue #{iso_week}</title>
</head>
<body style="margin:0; padding:0; background-color:#FFF1E5; color:#33302E; -webkit-font-smoothing:antialiased;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#FFF1E5;">
    <tr>
      <td align="center" style="padding:0 12px 36px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:680px; margin:0 auto;">

          <!-- Top Utility Bar -->
          <tr>
            <td style="background-color:#262A33; color:#F2DFCE; padding:9px 16px; border-bottom:3px solid #990F3D; font-family:{FONT_SANS}; font-size:11px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td style="color:#F2DFCE;">MULTI-AGENT EDITORIAL · ISSUE #{iso_week} · {escape(date_range)}</td>
                  <td align="right" style="color:#FFF8F2; font-weight:700;">후보 {total_discovered} → 제출 {total_submitted} → 최종 {total_approved}건</td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Masthead -->
          <tr>
            <td align="center" style="padding:22px 16px 16px; border-bottom:4px double #33302E;">
              <div style="font-family:{FONT_SANS}; font-size:10.5px; font-weight:700; letter-spacing:0.16em; color:#990F3D; text-transform:uppercase; margin-bottom:6px;">
                AUTHORITY-VERIFIED WEEKLY YOUTUBE BRIEFING
              </div>
              <div style="font-family:{FONT_SERIF}; font-size:30px; font-weight:900; letter-spacing:0.03em; color:#1A1816; line-height:1.15;">
                {escape(edition.publication_title)}
              </div>
              <div style="font-family:{FONT_SANS}; font-size:12.5px; color:#66605C; margin-top:6px;">
                {escape(edition.publication_subtitle)}
              </div>
              <div style="margin-top:14px; padding:11px 14px; background-color:#F2DFCE; border-top:1px solid #33302E; border-bottom:1px solid #33302E; font-family:{FONT_SERIF}; font-size:18px; font-weight:900; color:#1A1816; line-height:1.35;">
                {escape(edition.edition_headline)}
              </div>
              <div style="margin-top:10px; font-family:{FONT_SANS}; font-size:12px; color:#33302E;">
                {toc_links}
              </div>
            </td>
          </tr>

          <!-- Editor's Note -->
          <tr>
            <td style="padding-top:18px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#FFF8F2; border:1px solid #CCC1B7; border-left:5px solid #990F3D;">
                <tr>
                  <td style="padding:16px 18px;">
                    <div style="font-family:{FONT_SANS}; font-size:11px; font-weight:700; letter-spacing:0.12em; color:#990F3D; margin-bottom:8px;">
                      EDITOR-IN-CHIEF'S WEEKLY NOTE · 편집장의 말
                    </div>
                    <div style="font-family:{FONT_SERIF}; font-size:14.5px; line-height:1.75; color:#1A1816; margin-bottom:10px;">
                      {escape(edition.editors_note)}
                    </div>
                    {f'<div style="background-color:#F2DFCE; padding:8px 11px; margin-bottom:10px; font-family:{FONT_SANS}; font-size:12px; color:#66605C;"><strong>편집회의 조율:</strong> {escape(edition.coordination_summary)}</div>' if edition.coordination_summary else ''}
                    <div>{theme_pills}</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Front Page Lead & Highlights -->
          <tr>
            <td style="padding-top:18px;">
              {lead_html}
              {highlights_html}
            </td>
          </tr>

          <!-- 4 Newspaper Sections -->
          <tr>
            <td>
              {"".join(sections_blocks)}
              {dropped_rows}
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="padding-top:24px; border-top:1px solid #CCC1B7; font-family:{FONT_SANS}; font-size:11.5px; color:#66605C; text-align:center; line-height:1.6;">
              <strong>{escape(edition.publication_title)}</strong> · Standalone Email Edition<br />
              4개 도메인 데스크 에이전트 + 신문 편집장 에이전트 (권위 연사·기관 1차 발언 한정) · 발행 {escape(generated_str)}
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""


def write_editorial_email_html(
    edition: EditorialEdition,
    output_path: str | Path,
) -> Path:
    """Render and write the standalone email-ready HTML file."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    html = render_editorial_email_html(edition)
    path.write_text(html, encoding="utf-8")
    return path


write_editorial_email_standalone_html = write_editorial_email_html


def write_editorial_eml(
    edition: EditorialEdition,
    output_path: str | Path,
) -> Path:
    """Create a ready-to-send .eml draft file (X-Unsent: 1) wrapping the standalone email HTML."""
    now_kst = edition.generated_at.astimezone(KST)
    _, iso_week, _ = now_kst.isocalendar()
    subject = f"[주간 유튜브 신문 W{iso_week:02d}] {edition.edition_headline}"

    html_body = render_editorial_email_html(edition)
    plain_fallback = (
        f"{edition.publication_title} (Issue #{iso_week})\n"
        f"{edition.edition_headline}\n\n"
        f"{edition.editors_note}\n\n"
        "HTML을 지원하는 이메일 클라이언트에서 확인해 주세요."
    )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["X-Unsent"] = "1"
    msg.set_content(plain_fallback, subtype="plain", charset="utf-8")
    msg.add_alternative(html_body, subtype="html", charset="utf-8")

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(msg.as_bytes())
    return path
