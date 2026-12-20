"""Generate the unified Financial Times-style Hub index.html for GitHub Pages (docs/) and output/."""

from __future__ import annotations

import argparse
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))


def _extract_curation_meta(html_path: Path) -> dict[str, str]:
    if not html_path.exists():
        return {"available": "false", "updated": "미발행", "period": "-", "count": "-"}
    text = html_path.read_text(encoding="utf-8", errors="ignore")
    updated_m = re.search(r"발행일시:\s*([^<]+)", text)
    period_m = re.search(r"대상 기간:</strong>\s*([^<]+)", text)
    count_m = re.search(r"수록 기사:</strong>\s*([^<]+)", text)
    mtime_str = datetime.fromtimestamp(html_path.stat().st_mtime, tz=KST).strftime("%Y.%m.%d %H:%M KST")
    return {
        "available": "true",
        "updated": updated_m.group(1).strip() if updated_m else mtime_str,
        "period": period_m.group(1).strip() if period_m else "최근 7일",
        "count": count_m.group(1).strip() if count_m else "최신호 수록",
    }


def _extract_agent_meta(html_path: Path) -> dict[str, str]:
    if not html_path.exists():
        return {"available": "false", "updated": "미발행", "period": "-", "count": "-"}
    text = html_path.read_text(encoding="utf-8", errors="ignore")
    updated_m = re.search(r"생성 시각:\s*([^<]+)", text)
    period_m = re.search(r"수집 기간:\s*([^<]+)", text)
    approved_m = re.search(r"편집장 최종 채택\s*<strong>(\d+)</strong>", text)
    discovered_m = re.search(r"후보 탐색\s*<strong>(\d+)</strong>", text)
    mtime_str = datetime.fromtimestamp(html_path.stat().st_mtime, tz=KST).strftime("%Y.%m.%d %H:%M KST")
    if approved_m and discovered_m:
        count_str = f"최종 채택 {approved_m.group(1)}편 (후보 {discovered_m.group(1)}편 중 선별)"
    elif approved_m:
        count_str = f"최종 채택 {approved_m.group(1)}편"
    else:
        count_str = "최신호 수록"
    return {
        "available": "true",
        "updated": updated_m.group(1).strip() if updated_m else mtime_str,
        "period": period_m.group(1).strip() if period_m else "최근 7일",
        "count": count_str,
    }


def _extract_ai_tech_meta(html_path: Path) -> dict[str, str]:
    if not html_path.exists():
        return {"available": "false", "updated": "미발행", "period": "-", "count": "-"}
    text = html_path.read_text(encoding="utf-8", errors="ignore")
    updated_m = re.search(r"생성 시각:\s*([^<]+)", text)
    period_m = re.search(r"수집 기간:\s*([^<]+)", text)
    vid_m = re.search(r"(?:AI 기술 영상|프론티어 영상)\s*<strong>(\d+)</strong>", text)
    paper_m = re.search(r"AI 기술 논문\s*<strong>(\d+)</strong>", text)
    mtime_str = datetime.fromtimestamp(html_path.stat().st_mtime, tz=KST).strftime("%Y.%m.%d %H:%M KST")
    if vid_m and paper_m:
        count_str = f"AI 기술 영상 {vid_m.group(1)}편 · AI 기술 논문 {paper_m.group(1)}편"
    else:
        count_str = "최신호 수록"
    return {
        "available": "true",
        "updated": updated_m.group(1).strip() if updated_m else mtime_str,
        "period": period_m.group(1).strip() if period_m else "최근 7일",
        "count": count_str,
    }


def render_hub_html(target_dir: Path) -> str:
    now_kst = datetime.now(KST)
    iso_year, iso_week, _ = now_kst.isocalendar()
    built_at = now_kst.strftime("%Y.%m.%d %H:%M KST")

    curation_meta = _extract_curation_meta(target_dir / "weekly-youtube-curation.html")
    agent_meta = _extract_agent_meta(target_dir / "weekly_youtube_curation_agent.html")
    ai_tech_meta = _extract_ai_tech_meta(target_dir / "weekly_ai_tech_brief.html")

    curation_badge = (
        '<span class="status-badge ready">최신호 발행됨</span>'
        if curation_meta["available"] == "true"
        else '<span class="status-badge pending">발행 대기</span>'
    )
    agent_badge = (
        '<span class="status-badge ready">최신호 발행됨</span>'
        if agent_meta["available"] == "true"
        else '<span class="status-badge pending">발행 대기</span>'
    )
    ai_tech_badge = (
        '<span class="status-badge ready">최신호 발행됨</span>'
        if ai_tech_meta["available"] == "true"
        else '<span class="status-badge pending">발행 대기</span>'
    )

    return f"""<!DOCTYPE html>
<html lang="ko" data-theme="ft">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>WEEKLY YOUTUBE CURATION HUB — 주간 글로벌 리서치 유튜브 포털</title>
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
      --font-display: 'Cormorant Garamond', 'Gowun Batang', Georgia, serif;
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
      --font-display: 'Playfair', 'Noto Serif KR', Georgia, serif;
      --font-serif: 'Newsreader', 'Noto Serif KR', Georgia, serif;
      --font-sans: 'Barlow Condensed', 'Gothic A1', sans-serif;
    }}

    html[data-theme="wsj"] .edition-switcher {{ background-color: #111111; border-bottom-color: #333333; }}
    html[data-theme="wsj"] .edition-switcher-link.active {{ color: #FFFFFF; border-bottom-color: #C00000; background-color: rgba(192, 0, 0, 0.18); }}
    html[data-theme="wsj"] .top-bar {{ background-color: #F4F4F4; color: #111111; border-bottom: 1.5px solid #111111; font-variant-numeric: tabular-nums; letter-spacing: 0.04em; }}
    html[data-theme="wsj"] .masthead {{ border-top: 2px solid #111111; border-bottom: 3px double #111111; padding-top: 16px; padding-bottom: 16px; }}
    html[data-theme="wsj"] .masthead-title {{ font-family: 'Playfair', 'Noto Serif KR', Georgia, serif; font-variation-settings: 'wdth' 87.5, 'opsz' 72; font-weight: 900; letter-spacing: 0.05em; transform: scaleY(1.08); display: inline-block; }}
    html[data-theme="wsj"] .edition-card {{ border: 1px solid #D6D6D6; border-top: 2px solid #C00000; border-radius: 0; background: #FFFFFF; }}
    html[data-theme="wsj"] .edition-card.oxford {{ border-top-color: #111111; }}
    html[data-theme="wsj"] .edition-card.slate {{ border-top-color: #111111; }}
    html[data-theme="wsj"] .tag {{ background-color: transparent; border: 1px solid #D6D6D6; border-radius: 0; color: #111111; letter-spacing: 0.04em; text-transform: uppercase; }}
    html[data-theme="wsj"] .cta-btn {{ background-color: #111111; color: #FFFFFF; border-radius: 0; letter-spacing: 0.06em; text-transform: uppercase; }}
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

    * {{ box-sizing: border-box; margin: 0; padding: 0; }}

    body {{
      background-color: var(--ft-paper);
      color: var(--ft-body);
      font-family: var(--font-serif);
      line-height: 1.65;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      -webkit-font-smoothing: antialiased;
    }}

    /* Shared Edition Switcher Bar */
    .edition-switcher {{
      background-color: #1A1D24;
      border-bottom: 1px solid #3A3F4B;
      font-family: var(--font-sans);
      font-size: 12.5px;
      padding: 0 20px;
    }}

    .edition-switcher-inner {{
      max-width: 1180px;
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

    .top-bar {{
      background-color: var(--ft-slate);
      color: #F2DFCE;
      font-family: var(--font-sans);
      font-size: 12px;
      padding: 7px 20px;
      border-bottom: 2px solid var(--ft-claret);
    }}

    .top-bar-inner {{
      max-width: 1180px;
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 8px;
    }}

    .shell {{
      max-width: 1180px;
      width: 100%;
      margin: 0 auto;
      padding: 36px 20px 56px;
      flex: 1;
    }}

    .masthead {{
      text-align: center;
      padding-bottom: 24px;
      border-bottom: 3px double var(--ft-rule-dark);
      margin-bottom: 36px;
    }}

    .masthead-kicker {{
      font-family: var(--font-sans);
      font-size: 11.5px;
      font-weight: 700;
      letter-spacing: 0.16em;
      text-transform: uppercase;
      color: var(--ft-claret);
      margin-bottom: 10px;
    }}

    .masthead-title {{
      font-family: var(--font-display);
      font-size: clamp(30px, 5vw, 48px);
      font-weight: 900;
      color: var(--ft-ink);
      letter-spacing: -0.01em;
      line-height: 1.15;
    }}

    .masthead-sub {{
      margin-top: 10px;
      font-family: var(--font-sans);
      font-size: 15px;
      color: var(--ft-muted);
    }}

    .editions-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 28px;
    }}

    .edition-card {{
      background-color: var(--ft-paper-light);
      border: 1px solid var(--ft-rule);
      border-top: 4px solid var(--ft-claret);
      padding: 28px 26px 24px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      transition: transform 0.16s ease, box-shadow 0.16s ease;
    }}

    .edition-card.oxford {{
      border-top-color: var(--ft-oxford);
    }}

    .edition-card.slate {{
      border-top-color: var(--ft-slate);
    }}

    .edition-card:hover {{
      transform: translateY(-2px);
      box-shadow: 0 10px 26px rgba(26, 24, 22, 0.08);
    }}

    .card-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 14px;
      font-family: var(--font-sans);
    }}

    .card-kicker {{
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: var(--ft-claret);
    }}

    .edition-card.oxford .card-kicker {{
      color: var(--ft-oxford);
    }}

    .edition-card.slate .card-kicker {{
      color: var(--ft-slate);
    }}

    .status-badge {{
      font-size: 11px;
      font-weight: 700;
      padding: 3px 9px;
      border-radius: 2px;
    }}

    .status-badge.ready {{
      background-color: var(--ft-oxford-soft);
      color: var(--ft-oxford);
    }}

    .status-badge.pending {{
      background-color: var(--ft-wheat);
      color: var(--ft-muted);
    }}

    .card-title {{
      font-family: var(--font-display);
      font-size: 26px;
      font-weight: 800;
      color: var(--ft-ink);
      line-height: 1.25;
      margin-bottom: 8px;
    }}

    .card-subtitle {{
      font-family: var(--font-sans);
      font-size: 14px;
      font-weight: 600;
      color: var(--ft-body);
      margin-bottom: 14px;
    }}

    .card-desc {{
      font-size: 14px;
      color: var(--ft-muted);
      margin-bottom: 18px;
      line-height: 1.7;
    }}

    .tag-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-bottom: 20px;
      font-family: var(--font-sans);
    }}

    .tag {{
      font-size: 11.5px;
      padding: 3px 9px;
      background-color: var(--ft-wheat);
      color: var(--ft-body);
      border: 1px solid var(--ft-wheat-dark);
    }}

    .meta-box {{
      border-top: 1px solid var(--ft-rule);
      border-bottom: 1px solid var(--ft-rule);
      padding: 12px 0;
      margin-bottom: 20px;
      font-family: var(--font-sans);
      font-size: 12.5px;
      display: grid;
      gap: 5px;
      color: var(--ft-muted);
    }}

    .meta-box strong {{
      color: var(--ft-ink);
      font-weight: 600;
    }}

    .cta-btn {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      width: 100%;
      padding: 12px 18px;
      background-color: var(--ft-claret);
      color: #FFF1E5;
      text-decoration: none;
      font-family: var(--font-sans);
      font-size: 14px;
      font-weight: 700;
      letter-spacing: 0.02em;
      transition: opacity 0.15s ease;
    }}

    .edition-card.oxford .cta-btn {{
      background-color: var(--ft-oxford);
    }}

    .edition-card.slate .cta-btn {{
      background-color: var(--ft-slate);
    }}

    .cta-btn:hover {{
      opacity: 0.9;
    }}

    footer {{
      border-top: 1px solid var(--ft-rule);
      padding: 18px 20px 30px;
      font-family: var(--font-sans);
      font-size: 12px;
      color: var(--ft-muted);
    }}

    .footer-inner {{
      max-width: 1180px;
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 8px;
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
          <a class="edition-switcher-link active" href="index.html" aria-current="page">허브 홈</a>
          <a class="edition-switcher-link" href="weekly-youtube-curation.html">경제 · 지정학 채널 브리프</a>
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
      <span>WEEKLY YOUTUBE RESEARCH PORTAL · ISO {iso_year}-W{iso_week:02d}</span>
      <span>매주 토요일 자동 발행 (GitHub Actions) · 허브 갱신: {built_at}</span>
    </div>
  </div>

  <main class="shell">
    <header class="masthead">
      <div class="masthead-kicker">Global Macro · Geopolitics · AI Multi-Agent Intelligence</div>
      <h1 class="masthead-title">WEEKLY YOUTUBE CURATION</h1>
      <p class="masthead-sub">매주 자동 수집·요약되는 세 가지 주간 글로벌 리서치·AI 기술 에디션을 선택해 열람하세요.</p>
    </header>

    <section class="editions-grid">
      <article class="edition-card">
        <div>
          <div class="card-header">
            <span class="card-kicker">Edition 01 · Monitored Channels</span>
            {curation_badge}
          </div>
          <h2 class="card-title">THE WEEKLY BRIEFING</h2>
          <div class="card-subtitle">경제 · 지정학 채널 브리프</div>
          <p class="card-desc">
            글로벌 주요 투자은행·리서치 기관(Goldman Sachs, Morgan Stanley, Yardeni, DoubleLine 등)과
            국제통상·지정학 싱크탱크(CSIS, PIIE, Brookings, CFR, Bruegel 등)의 최근 1주일 영상을 빠짐없이 정리합니다.
          </p>
          <div class="tag-row">
            <span class="tag">거시경제 · 금융시장</span>
            <span class="tag">국제통상 · 관세</span>
            <span class="tag">지정학 · CRINK</span>
            <span class="tag">지정 채널 전수 요약</span>
          </div>
          <div class="meta-box">
            <div><strong>최근 발행:</strong> {curation_meta["updated"]}</div>
            <div><strong>대상 기간:</strong> {curation_meta["period"]}</div>
            <div><strong>수록 분량:</strong> {curation_meta["count"]}</div>
          </div>
        </div>
        <a class="cta-btn" href="weekly-youtube-curation.html">경제 · 지정학 채널 브리프 보기 →</a>
      </article>

      <article class="edition-card slate">
        <div>
          <div class="card-header">
            <span class="card-kicker">Edition 02 · Multi-Agent Newsroom</span>
            {agent_badge}
          </div>
          <h2 class="card-title">AI EDITORIAL EDITION</h2>
          <div class="card-subtitle">경제 · 지정학 · AI 산업 큐레이션 브리프</div>
          <p class="card-desc">
            금융·주식시장, 지정학 및 AI 산업(프론티어모델·하이퍼스케일러·AI 적용산업)을 다루는
            3개 도메인 리포터와 편집장 에이전트가 1면 톱기사와 섹션별 주요 기사를 엄선합니다.
          </p>
          <div class="tag-row">
            <span class="tag">금융 · 주식시장</span>
            <span class="tag">프론티어모델</span>
            <span class="tag">하이퍼스케일러</span>
            <span class="tag">AI 적용산업</span>
            <span class="tag">지정학</span>
          </div>
          <div class="meta-box">
            <div><strong>최근 발행:</strong> {agent_meta["updated"]}</div>
            <div><strong>수집 기간:</strong> {agent_meta["period"]}</div>
            <div><strong>편집 결과:</strong> {agent_meta["count"]}</div>
          </div>
        </div>
        <a class="cta-btn" href="weekly_youtube_curation_agent.html">경제 · 지정학 · AI 산업 큐레이션 브리프 보기 →</a>
      </article>

      <article class="edition-card oxford">
        <div>
          <div class="card-header">
            <span class="card-kicker">Edition 03 · Frontier AI Videos &amp; Papers</span>
            {ai_tech_badge}
          </div>
          <h2 class="card-title">WEEKLY AI TECHNOLOGY BRIEF</h2>
          <div class="card-subtitle">AI 기술 큐레이션 브리프</div>
          <p class="card-desc">
            OpenAI·Anthropic·Google DeepMind·xAI 전·현직 네임드 연사의 순수 AI 기술 영상(YouTube·X)과
            최신 AI 기술 논문(1,000자 요약·키워드 필터)을 데스크 에이전트와 총괄 편집장이 중요도순으로 배치합니다.
          </p>
          <div class="tag-row">
            <span class="tag">AI 기술 영상 (YouTube·X)</span>
            <span class="tag">AI 기술 논문 1,000자</span>
            <span class="tag">편집장 중요도 배치</span>
            <span class="tag">키워드 필터링</span>
          </div>
          <div class="meta-box">
            <div><strong>최근 발행:</strong> {ai_tech_meta["updated"]}</div>
            <div><strong>수집 기간:</strong> {ai_tech_meta["period"]}</div>
            <div><strong>수록 분량:</strong> {ai_tech_meta["count"]}</div>
          </div>
        </div>
        <a class="cta-btn" href="weekly_ai_tech_brief.html">AI 기술 큐레이션 브리프 보기 →</a>
      </article>
    </section>
  </main>

  <footer>
    <div class="footer-inner">
      <span>Weekly YouTube Curation Hub · Powered by Gemini AI &amp; GitHub Pages</span>
      <span>매주 토요일 오전 10:17 KST 자동 업데이트</span>
    </div>
  </footer>
  <script>
    (function () {{
      var htmlEl = document.documentElement;
      var toggle = document.getElementById('theme-toggle');
      var labelFt = document.getElementById('label-ft');
      var labelWsj = document.getElementById('label-wsj');
      function syncLinks(mode) {{
        document.querySelectorAll('a[href$=".html"]').forEach(function (a) {{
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
      var fsTarget = document.querySelector('.shell');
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Build docs/index.html hub page for both weekly YouTube editions.")
    parser.add_argument(
        "--dir",
        type=str,
        default="docs",
        help="Target directory containing the edition HTML files (default: docs).",
    )
    args = parser.parse_args()

    base_dir = Path(__file__).resolve().parent
    target_dir = Path(args.dir)
    if not target_dir.is_absolute():
        target_dir = base_dir / target_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    index_path = target_dir / "index.html"
    index_path.write_text(render_hub_html(target_dir), encoding="utf-8")
    print(f"Hub index generated: {index_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
