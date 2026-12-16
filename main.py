"""CLI entrypoint for the YouTube Monitoring Personal Agent system (Local & GCP Cloud Run Job)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from core.gemini_summarizer import GeminiSummarizer
from core.state_store import create_state_store
from core.telegram_notifier import TelegramNotifier
from core.youtube_monitor import YouTubeMonitor
from orchestrator import PersonalAgentOrchestrator


def _str_to_bool(val: str | None, default: bool = False) -> bool:
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "y", "on"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="YouTube Monitoring & Gemini Summarization Personal Agent Orchestrator"
    )
    parser.add_argument(
        "--agent",
        type=str,
        default=None,
        help="Run only a specific agent ID (e.g., 'economy'). Defaults to all enabled agents.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run summarization and print messages without sending to Telegram or saving state.",
    )
    parser.add_argument(
        "--seed-only",
        action="store_true",
        help="Record all currently visible RSS videos as processed without summarizing or sending.",
    )
    parser.add_argument(
        "--max-videos",
        type=int,
        default=None,
        help="Limit number of new videos processed per agent (useful for smoke testing).",
    )
    parser.add_argument(
        "--lookback-hours",
        type=int,
        default=None,
        help="Override LOOKBACK_HOURS (0 = no time cutoff).",
    )
    parser.add_argument(
        "--test-telegram",
        action="store_true",
        help="Send a quick connectivity test message to Telegram and exit.",
    )
    parser.add_argument(
        "--send-heartbeat",
        action="store_true",
        help="Send the daily survival/heartbeat notification immediately for enabled agents and exit.",
    )
    return parser.parse_args()


def main() -> int:
    load_dotenv()
    args = parse_args()

    log_level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, log_level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    )
    # Prevent API keys and Telegram bot tokens in request URLs from appearing in logs
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)

    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    notifier = (
        TelegramNotifier(bot_token=bot_token, default_chat_id=chat_id)
        if bot_token and chat_id
        else None
    )

    if args.test_telegram:
        agents_dir = Path(__file__).resolve().parent / "agents"
        if args.agent:
            temp_orch = PersonalAgentOrchestrator(
                agents_dir=agents_dir,
                monitor=YouTubeMonitor(),
                state_store=create_state_store("local"),
                notifier=notifier,
            )
            agent_cfg = temp_orch.load_agents(target_agent_id=args.agent)[0]
            target_notifier = temp_orch.get_notifier_for_agent(agent_cfg)
            if not target_notifier:
                logging.error(
                    "Telegram bot token (%s) and chat ID must be configured.",
                    agent_cfg.telegram_bot_token_env,
                )
                return 1
            target_notifier.send_message(
                f"✅ <b>[{agent_cfg.telegram_channel_name}]</b> 텔레그램 연동 테스트가 정상적으로 완료되었습니다!\n"
                "매시간 신규 유튜브 영상을 감지하여 500자 이내 요약 및 추천 시청 구간을 보내드립니다.",
                chat_id=agent_cfg.telegram_chat_id,
                parse_mode="HTML",
            )
            logging.info("Telegram test message sent successfully for agent '%s'.", args.agent)
            return 0
        if not notifier:
            logging.error("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be configured.")
            return 1
        notifier.send_message(
            "✅ <b>[경제 유튜브 요약]</b> 텔레그램 연동 테스트가 정상적으로 완료되었습니다!\n"
            "매시간 신규 유튜브 영상을 감지하여 500자 이내 요약 및 추천 시청 구간을 보내드립니다.",
            parse_mode="HTML",
        )
        logging.info("Telegram test message sent successfully.")
        return 0

    state_store = create_state_store(
        backend=os.getenv("STATE_BACKEND", "local"),
        local_path=os.getenv("LOCAL_STATE_PATH", "data/processed_videos.json"),
        gcs_bucket=os.getenv("GCS_STATE_BUCKET", ""),
        gcs_blob=os.getenv("GCS_STATE_BLOB", "state/processed_videos.json"),
    )

    gemini_api_key = os.getenv("GEMINI_API_KEY", "")
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    summarizer = (
        None
        if args.seed_only
        else GeminiSummarizer(api_key=gemini_api_key, model=gemini_model)
    )

    lookback_hours = int(os.getenv("LOOKBACK_HOURS", "48"))
    seed_on_empty = _str_to_bool(os.getenv("SEED_ON_EMPTY_STATE"), default=True)
    heartbeat_hour_kst = int(os.getenv("HEARTBEAT_HOUR_KST", "8"))

    youtube_api_key = os.getenv("YOUTUBE_API_KEY", "")
    agents_dir = Path(__file__).resolve().parent / "agents"
    orchestrator = PersonalAgentOrchestrator(
        agents_dir=agents_dir,
        monitor=YouTubeMonitor(youtube_api_key=youtube_api_key),
        state_store=state_store,
        summarizer=summarizer,
        notifier=notifier,
        lookback_hours=lookback_hours,
        seed_on_empty_state=seed_on_empty,
        heartbeat_hour_kst=heartbeat_hour_kst,
    )

    if args.send_heartbeat:
        state_store.load()
        for agent in orchestrator.load_agents(target_agent_id=args.agent):
            from orchestrator import RunStats

            dummy_stats = RunStats(
                agent_id=agent.id,
                channels_checked=sum(1 for c in agent.channels if c.enabled),
            )
            orchestrator._maybe_send_daily_heartbeat(
                agent=agent,
                stats=dummy_stats,
                dry_run=args.dry_run,
                force=True,
            )
        return 0

    orchestrator.run(
        target_agent_id=args.agent,
        dry_run=args.dry_run,
        seed_only=args.seed_only,
        max_videos=args.max_videos,
        lookback_override=args.lookback_hours,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
