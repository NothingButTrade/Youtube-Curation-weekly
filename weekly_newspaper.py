"""CLI generator for the Financial Times-style Weekly YouTube Newspaper HTML Dashboard."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from dotenv import load_dotenv

from core.email_newspaper_renderer import write_email_standalone_html
from core.models import AgentConfig, VideoItem
from core.newspaper_renderer import write_weekly_newspaper_html
from core.newspaper_summarizer import ArticleCache, NewspaperSummarizer
from core.youtube_monitor import YouTubeMonitor

logger = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a Financial Times-style Weekly Newspaper HTML Dashboard from monitored YouTube channels."
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="Lookback window in days (default: 7 for weekly edition).",
    )
    parser.add_argument(
        "--since-last-saturday",
        action="store_true",
        help="Collect videos published since previous Saturday 00:00 KST (overrides --days window).",
    )
    parser.add_argument(
        "--agent",
        type=str,
        default=None,
        help="Optional agent ID filter (e.g., 'economy' or 'geopolitics_trade'). Defaults to all enabled agents.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="output/weekly-youtube-curation.html",
        help="Output HTML file path (default: output/weekly-youtube-curation.html).",
    )
    parser.add_argument(
        "--cache",
        type=str,
        default="data/weekly_newspaper_cache.json",
        help="Local JSON cache file for summarized newspaper articles.",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore cached summaries and re-summarize all fetched videos via Gemini.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Number of concurrent Gemini summarization workers (default: 4).",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the generated HTML dashboard in the default web browser.",
    )
    return parser.parse_args()


def load_enabled_agents(agents_dir: Path, target_agent_id: str | None = None) -> list[AgentConfig]:
    configs: list[AgentConfig] = []
    for path in sorted(agents_dir.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not raw:
            continue
        cfg = AgentConfig.model_validate(raw)
        if target_agent_id and cfg.id != target_agent_id:
            continue
        if not cfg.enabled:
            continue
        configs.append(cfg)
    if target_agent_id and not configs:
        raise ValueError(f"Enabled agent '{target_agent_id}' not found in {agents_dir}")
    return configs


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
    logging.getLogger("httpx2").setLevel(logging.WARNING)

    base_dir = Path(__file__).resolve().parent
    agents_dir = base_dir / "agents"
    agents = load_enabled_agents(agents_dir, target_agent_id=args.agent)
    logger.info("Loaded %d enabled agent(s).", len(agents))

    lookback_hours = max(1, args.days) * 24
    published_after: datetime | None = None
    if args.since_last_saturday:
        start_kst = previous_saturday_midnight_kst()
        published_after = start_kst.astimezone(timezone.utc)
        logger.info(
            "Using previous Saturday 00:00 KST cutoff: %s (UTC: %s)",
            start_kst.strftime("%Y-%m-%d %H:%M:%S KST"),
            published_after.strftime("%Y-%m-%d %H:%M:%S UTC"),
        )
    monitor = YouTubeMonitor(youtube_api_key=os.getenv("YOUTUBE_API_KEY", ""))

    discovered: list[tuple[VideoItem, AgentConfig]] = []
    seen_video_ids: set[str] = set()

    for agent in agents:
        for channel in agent.channels:
            if not channel.enabled:
                continue
            try:
                videos = monitor.fetch_recent_videos(
                    channel,
                    lookback_hours=lookback_hours,
                    published_after=published_after,
                )
                for video in videos:
                    if video.video_id in seen_video_ids:
                        continue
                    seen_video_ids.add(video.video_id)
                    discovered.append((video, agent))
            except Exception as exc:
                logger.error("[%s] Failed to fetch '%s': %s", agent.id, channel.name, exc)

    logger.info(
        "Discovered %d unique video(s) across the last %d day(s).",
        len(discovered),
        args.days,
    )

    cache = ArticleCache(base_dir / args.cache)
    cache.load()

    gemini_api_key = os.getenv("GEMINI_API_KEY", "")
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    summarizer = NewspaperSummarizer(api_key=gemini_api_key, model=gemini_model)

    articles = summarizer.summarize_batch(
        items=discovered,
        cache=cache,
        refresh=args.refresh,
        max_workers=max(1, args.workers),
    )

    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = base_dir / output_path

    written_path = write_weekly_newspaper_html(
        articles=articles,
        output_path=output_path,
        days=args.days,
    )

    # Also save a dated archive copy next to the main file
    today_tag = datetime.now(KST).strftime("%Y%m%d")
    base_stem = written_path.stem
    dated_path = written_path.with_name(f"{base_stem}_{today_tag}{written_path.suffix}")
    if dated_path != written_path:
        dated_path.write_text(written_path.read_text(encoding="utf-8"), encoding="utf-8")

    # Also generate zero-JS, inline-styled standalone HTML for email distribution
    email_path = written_path.with_name(f"{base_stem}_email{written_path.suffix}")
    write_email_standalone_html(
        articles=articles,
        output_path=email_path,
        days=args.days,
    )
    dated_email_path = written_path.with_name(f"{base_stem}_email_{today_tag}{written_path.suffix}")
    dated_email_path.write_text(email_path.read_text(encoding="utf-8"), encoding="utf-8")

    logger.info("Weekly Newspaper HTML generated: %s (%d articles)", written_path, len(articles))
    logger.info("Dated archive copy saved: %s", dated_path)
    logger.info("Email-ready standalone HTML generated: %s", email_path)
    logger.info("Dated email archive copy saved: %s", dated_email_path)

    if args.open:
        webbrowser.open(written_path.as_uri())

    return 0


if __name__ == "__main__":
    sys.exit(main())
