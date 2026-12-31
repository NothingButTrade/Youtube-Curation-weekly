"""CLI entry point for the Multi-Agent Editorial Weekly YouTube Newspaper.

Runs 4 autonomous domain reporter agents (Finance/Markets, AI Tech, Hyperscalers,
Geopolitics) to discover, evaluate, and draft high-impact YouTube video articles,
then convenes the Editor-in-Chief agent to coordinate across sections, resolve
overlaps, select Front Page stories, and render the final FT-style HTML edition.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from dotenv import load_dotenv

from core.editor_agent import EditorInChiefAgent
from core.gemini_cost_config import get_editor_model
from core.editorial_models import (
    EditorAgentConfig,
    EditorialEdition,
    SectionAgentConfig,
    SectionDeskReport,
)
from core.editorial_email_renderer import (
    write_editorial_email_standalone_html,
    write_editorial_eml,
)
from core.editorial_renderer import write_editorial_newspaper_html
from core.section_agent import DraftCache, SectionReporterAgent
from core.youtube_discovery import YouTubeDiscoveryEngine

logger = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))

SECTION_DISPLAY_ORDER = [
    "finance_markets",
    "frontier_models",
    "hyperscalers",
    "ai_adoption",
    "geopolitics",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate a Multi-Agent Editorial Weekly YouTube Newspaper HTML page "
            "(4 Section Reporter Agents + 1 Editor-in-Chief Agent)."
        )
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="Lookback window in days (default: 7).",
    )
    parser.add_argument(
        "--since-last-saturday",
        action="store_true",
        help="Collect videos published since previous Saturday 00:00 KST (overrides --days window).",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="output/weekly_youtube_curation_agent.html",
        help="Output HTML file path (default: output/weekly_youtube_curation_agent.html).",
    )
    parser.add_argument(
        "--cache",
        type=str,
        default="data/editorial_draft_cache.json",
        help="Local JSON cache for section article drafts.",
    )
    parser.add_argument(
        "--edition-json",
        type=str,
        default="data/editorial_edition_latest.json",
        help="Path to save/load the structured EditorialEdition JSON.",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore cached article drafts and re-summarize all selected videos.",
    )
    parser.add_argument(
        "--render-only",
        action="store_true",
        help="Re-render HTML directly from --edition-json without calling YouTube/Gemini APIs.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=3,
        help="Concurrent Gemini summarization workers per section (default: 3).",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the generated HTML newspaper in the default browser.",
    )
    return parser.parse_args()


def load_section_configs(sections_dir: Path) -> list[SectionAgentConfig]:
    configs: list[SectionAgentConfig] = []
    for path in sorted(sections_dir.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not raw:
            continue
        cfg = SectionAgentConfig.model_validate(raw)
        if cfg.enabled:
            configs.append(cfg)

    order_index = {sid: idx for idx, sid in enumerate(SECTION_DISPLAY_ORDER)}
    configs.sort(key=lambda c: (order_index.get(c.id, 999), c.id))
    return configs


def load_editor_config(editor_path: Path) -> EditorAgentConfig:
    raw = yaml.safe_load(editor_path.read_text(encoding="utf-8"))
    return EditorAgentConfig.model_validate(raw)


def previous_saturday_midnight_kst(now_kst: datetime | None = None) -> datetime:
    """Return previous Saturday 10:00:00 KST (matches Saturday 10:17 KST schedule with ~17m buffer)."""
    now = now_kst or datetime.now(KST)
    days_since_sat = (now.weekday() - 5) % 7
    candidate = (now - timedelta(days=days_since_sat)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    if days_since_sat == 0 and now >= candidate:
        return candidate - timedelta(days=7)
    if candidate > now:
        return candidate - timedelta(days=7)
    return candidate


def main() -> int:
    load_dotenv()
    args = parse_args()

    logging.basicConfig(
        level=getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("google_genai").setLevel(logging.WARNING)

    base_dir = Path(__file__).resolve().parent
    edition_json_path = Path(args.edition_json)
    if not edition_json_path.is_absolute():
        edition_json_path = base_dir / edition_json_path

    if args.render_only:
        if not edition_json_path.exists():
            raise FileNotFoundError(
                f"Cannot --render-only: {edition_json_path} does not exist."
            )
        raw_edition = json.loads(edition_json_path.read_text(encoding="utf-8"))
        edition = EditorialEdition.model_validate(raw_edition)
        logger.info("Loaded existing edition from %s", edition_json_path)
    else:
        sections_dir = base_dir / "editorial_agents" / "sections"
        editor_path = base_dir / "editorial_agents" / "editor.yaml"

        section_configs = load_section_configs(sections_dir)
        editor_config = load_editor_config(editor_path)
        logger.info(
            "Loaded %d section reporter agent(s) + Editor-in-Chief '%s'.",
            len(section_configs),
            editor_config.name,
        )

        youtube_api_key = os.getenv("YOUTUBE_API_KEY", "")
        gemini_api_key = os.getenv("GEMINI_API_KEY", "")
        gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

        discovery = YouTubeDiscoveryEngine(youtube_api_key=youtube_api_key)
        cache_path = Path(args.cache)
        if not cache_path.is_absolute():
            cache_path = base_dir / cache_path
        draft_cache = DraftCache(cache_path)
        draft_cache.load()

        published_after: datetime | None = None
        if args.since_last_saturday:
            start_kst = previous_saturday_midnight_kst()
            published_after = start_kst.astimezone(timezone.utc)
            logger.info(
                "Using previous Saturday 00:00 KST cutoff: %s (UTC: %s)",
                start_kst.strftime("%Y-%m-%d %H:%M:%S KST"),
                published_after.strftime("%Y-%m-%d %H:%M:%S UTC"),
            )

        # Phase 1: Run each domain Section Reporter Agent
        section_reports: list[SectionDeskReport] = []
        for sec_cfg in section_configs:
            agent = SectionReporterAgent(
                config=sec_cfg,
                discovery=discovery,
                gemini_api_key=gemini_api_key,
                model=gemini_model,
            )
            report = agent.run(
                days=args.days,
                cache=draft_cache,
                refresh=args.refresh,
                max_workers=max(1, args.workers),
                published_after=published_after,
            )
            section_reports.append(report)

        # Phase 2: Convene Editor-in-Chief Agent on higher-tier model (full reasoning preserved)
        editor_model = get_editor_model(fallback=gemini_model)
        editor = EditorInChiefAgent(
            config=editor_config,
            section_configs=section_configs,
            gemini_api_key=gemini_api_key,
            model=editor_model,
        )
        edition = editor.curate_edition(reports=section_reports, days=args.days)

        # Persist structured edition JSON
        edition_json_path.parent.mkdir(parents=True, exist_ok=True)
        edition_json_path.write_text(
            json.dumps(edition.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("Saved structured EditorialEdition JSON: %s", edition_json_path)

    # Phase 3: Render FT-style HTML page + dated archive
    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = base_dir / output_path

    written_path = write_editorial_newspaper_html(edition=edition, output_path=output_path)

    today_tag = datetime.now(KST).strftime("%Y%m%d")
    base_stem = written_path.stem
    dated_path = written_path.with_name(f"{base_stem}_{today_tag}{written_path.suffix}")
    if dated_path != written_path:
        dated_path.write_text(written_path.read_text(encoding="utf-8"), encoding="utf-8")

    # Also generate zero-JS, inline-styled standalone HTML & ready-to-send .eml for email distribution
    email_path = written_path.with_name(f"{base_stem}_email{written_path.suffix}")
    write_editorial_email_standalone_html(edition=edition, output_path=email_path)
    dated_email_path = written_path.with_name(f"{base_stem}_email_{today_tag}{written_path.suffix}")
    dated_email_path.write_text(email_path.read_text(encoding="utf-8"), encoding="utf-8")

    eml_path = written_path.with_name(f"{base_stem}_email.eml")
    write_editorial_eml(edition=edition, output_path=eml_path)
    dated_eml_path = written_path.with_name(f"{base_stem}_email_{today_tag}.eml")
    dated_eml_path.write_bytes(eml_path.read_bytes())

    total_approved = sum(len(v) for v in edition.sections.values())
    logger.info(
        "Editorial Weekly Newspaper HTML generated: %s (%d approved articles, %d coordinated/dropped)",
        written_path,
        total_approved,
        len(edition.dropped_articles),
    )
    logger.info("Dated archive copy saved: %s", dated_path)
    logger.info("Standalone email HTML generated: %s", email_path)
    logger.info("Dated standalone email copy saved: %s", dated_email_path)

    if args.open:
        webbrowser.open(written_path.as_uri())

    return 0


if __name__ == "__main__":
    sys.exit(main())
