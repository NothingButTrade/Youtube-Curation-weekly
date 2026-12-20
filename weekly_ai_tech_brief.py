"""CLI entry point for WEEKLY AI TECHNOLOGY BRIEF.

Independently curates:
1) Frontier AI Speaker Videos from YouTube & X (OpenAI, Anthropic, Google DeepMind/Gemini, xAI, etc.)
2) Weekly AI Research Papers (Hugging Face Daily Papers + arXiv) summarized in <=1,000 Korean chars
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

from core.ai_tech_models import AITechBriefConfig, AITechBriefEdition
from core.ai_tech_pipeline import AITechBriefAgent, PaperSummaryCache, VideoDraftCache
from core.ai_tech_renderer import write_ai_tech_brief_html

logger = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate WEEKLY AI TECHNOLOGY BRIEF (Frontier AI Videos + Research Papers)."
    )
    parser.add_argument("--days", type=int, default=7, help="Lookback window in days (default: 7).")
    parser.add_argument(
        "--since-last-saturday",
        action="store_true",
        help="Collect since previous Saturday 10:00 KST (matches weekly schedule).",
    )
    parser.add_argument(
        "--config",
        type=str,
        default="editorial_agents/ai_tech_brief.yaml",
        help="YAML configuration file path.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="output/weekly_ai_tech_brief.html",
        help="Output HTML path (default: output/weekly_ai_tech_brief.html).",
    )
    parser.add_argument(
        "--edition-json",
        type=str,
        default="data/ai_tech_brief_latest.json",
        help="Path to save/load structured AITechBriefEdition JSON.",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore local caches and re-summarize all videos and papers.",
    )
    parser.add_argument(
        "--render-only",
        action="store_true",
        help="Re-render HTML directly from --edition-json without calling APIs.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Concurrent Gemini summarization workers (default: 4).",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open generated HTML in default browser.",
    )
    return parser.parse_args()


def previous_saturday_cutoff_kst(now_kst: datetime | None = None) -> datetime:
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
            raise FileNotFoundError(f"Cannot --render-only: {edition_json_path} does not exist.")
        edition = AITechBriefEdition.model_validate(
            json.loads(edition_json_path.read_text(encoding="utf-8"))
        )
        logger.info("Loaded existing AI Tech Brief edition from %s", edition_json_path)
    else:
        cfg_path = Path(args.config)
        if not cfg_path.is_absolute():
            cfg_path = base_dir / cfg_path
        raw_cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        cfg = AITechBriefConfig.model_validate(raw_cfg)

        published_after: datetime | None = None
        if args.since_last_saturday:
            start_kst = previous_saturday_cutoff_kst()
            published_after = start_kst.astimezone(timezone.utc)
            logger.info("Using previous Saturday cutoff: %s", start_kst.strftime("%Y-%m-%d %H:%M KST"))

        video_cache = VideoDraftCache(base_dir / "data" / "ai_tech_video_cache.json")
        paper_cache = PaperSummaryCache(base_dir / "data" / "ai_tech_paper_cache.json")
        video_cache.load()
        paper_cache.load()

        agent = AITechBriefAgent(
            config=cfg,
            youtube_api_key=os.getenv("YOUTUBE_API_KEY", ""),
            gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            x_bearer_token=os.getenv("X_BEARER_TOKEN", ""),
        )
        edition = agent.run(
            days=args.days,
            published_after=published_after,
            video_cache=video_cache,
            paper_cache=paper_cache,
            refresh=args.refresh,
            max_workers=max(1, args.workers),
        )

        edition_json_path.parent.mkdir(parents=True, exist_ok=True)
        edition_json_path.write_text(
            json.dumps(edition.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("Saved structured AITechBriefEdition JSON: %s", edition_json_path)

    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = base_dir / output_path
    written = write_ai_tech_brief_html(edition=edition, output_path=output_path)

    today_tag = datetime.now(KST).strftime("%Y%m%d")
    dated_path = written.with_name(f"{written.stem}_{today_tag}{written.suffix}")
    if dated_path != written:
        dated_path.write_text(written.read_text(encoding="utf-8"), encoding="utf-8")

    logger.info(
        "WEEKLY AI TECHNOLOGY BRIEF generated: %s (%d videos, %d papers)",
        written,
        len(edition.videos),
        len(edition.papers),
    )
    if args.open:
        webbrowser.open(written.as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
