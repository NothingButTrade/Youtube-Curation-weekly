"""Personal Agent Orchestrator for YouTube channel monitoring, Gemini summarization, and Telegram alerts."""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import yaml

from core.gemini_summarizer import GeminiSummarizer
from core.models import AgentConfig, VideoItem
from core.state_store import BaseStateStore
from core.telegram_notifier import TelegramNotifier
from core.youtube_monitor import YouTubeMonitor

logger = logging.getLogger(__name__)


@dataclass
class RunStats:
    agent_id: str
    channels_checked: int = 0
    videos_discovered: int = 0
    videos_seeded: int = 0
    videos_sent: int = 0
    videos_skipped: int = 0
    errors: list[str] = field(default_factory=list)


class PersonalAgentOrchestrator:
    """Loads domain agent configs and orchestrates hourly monitoring & delivery."""

    def __init__(
        self,
        agents_dir: str | Path,
        monitor: YouTubeMonitor,
        state_store: BaseStateStore,
        summarizer: Optional[GeminiSummarizer] = None,
        notifier: Optional[TelegramNotifier] = None,
        lookback_hours: int = 48,
        seed_on_empty_state: bool = True,
        heartbeat_hour_kst: int = 8,
    ) -> None:
        self.agents_dir = Path(agents_dir)
        self.monitor = monitor
        self.state_store = state_store
        self.summarizer = summarizer
        self.notifier = notifier
        self.lookback_hours = lookback_hours
        self.seed_on_empty_state = seed_on_empty_state
        self.heartbeat_hour_kst = heartbeat_hour_kst
        self._notifier_cache: dict[str, TelegramNotifier] = {}

    def get_notifier_for_agent(self, agent: AgentConfig) -> Optional[TelegramNotifier]:
        """Return the TelegramNotifier for this agent (supports per-agent bot token env vars)."""
        env_var = (agent.telegram_bot_token_env or "TELEGRAM_BOT_TOKEN").strip()
        if env_var == "TELEGRAM_BOT_TOKEN" and self.notifier is not None:
            return self.notifier
        if env_var in self._notifier_cache:
            return self._notifier_cache[env_var]
        token = os.getenv(env_var, "").strip()
        default_chat_id = (
            agent.telegram_chat_id
            or (self.notifier.default_chat_id if self.notifier else "")
            or os.getenv("TELEGRAM_CHAT_ID", "")
        )
        if token and default_chat_id:
            notifier = TelegramNotifier(bot_token=token, default_chat_id=default_chat_id)
            self._notifier_cache[env_var] = notifier
            return notifier
        return self.notifier

    def load_agents(self, target_agent_id: Optional[str] = None) -> list[AgentConfig]:
        """Load all enabled agent YAML configs from agents_dir."""
        if not self.agents_dir.exists():
            raise FileNotFoundError(f"Agents directory not found: {self.agents_dir}")

        configs: list[AgentConfig] = []
        for path in sorted(self.agents_dir.glob("*.yaml")):
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            if not raw:
                continue
            cfg = AgentConfig.model_validate(raw)
            if target_agent_id and cfg.id != target_agent_id:
                continue
            if not cfg.enabled:
                logger.info("Skipping disabled agent: %s", cfg.id)
                continue
            configs.append(cfg)

        if target_agent_id and not configs:
            raise ValueError(f"Enabled agent '{target_agent_id}' not found in {self.agents_dir}")
        return configs

    def _run_single_agent(
        self,
        agent: AgentConfig,
        dry_run: bool = False,
        seed_only: bool = False,
        max_videos: Optional[int] = None,
        lookback_override: Optional[int] = None,
    ) -> RunStats:
        stats = RunStats(agent_id=agent.id)
        lookback = self.lookback_hours if lookback_override is None else lookback_override

        is_initial_seed = seed_only or (
            self.seed_on_empty_state and self.state_store.is_empty_for_agent(agent.id)
        )
        if is_initial_seed:
            logger.info(
                "[%s] Initial seed mode active: recording existing videos without sending Telegram alerts.",
                agent.id,
            )
            # In seed mode, fetch all entries in the RSS feed (lookback=0)
            lookback = 0

        new_videos: list[VideoItem] = []
        for channel in agent.channels:
            if not channel.enabled:
                continue
            stats.channels_checked += 1
            try:
                videos = self.monitor.fetch_recent_videos(channel, lookback_hours=lookback)
                stats.videos_discovered += len(videos)
                for video in videos:
                    if self.state_store.is_processed(agent.id, video.video_id):
                        stats.videos_skipped += 1
                    else:
                        new_videos.append(video)
            except Exception as exc:
                err_msg = f"[{agent.id}] Channel '{channel.name}' fetch failed: {exc}"
                logger.error(err_msg)
                stats.errors.append(err_msg)

        if not new_videos:
            logger.info("[%s] No new videos found.", agent.id)
            return stats

        # Chronological order across channels
        new_videos.sort(key=lambda v: v.published_at)

        if is_initial_seed:
            for video in new_videos:
                self.state_store.mark_processed(agent.id, video, status="seeded")
                stats.videos_seeded += 1
            if not dry_run:
                self.state_store.save()
            logger.info(
                "[%s] Seeded %d existing video(s). Future runs will only process newer uploads.",
                agent.id,
                stats.videos_seeded,
            )
            return stats

        if max_videos is not None and max_videos > 0:
            # Take the most recent N videos when testing with --max-videos
            new_videos = new_videos[-max_videos:]

        if self.summarizer is None:
            raise RuntimeError("GeminiSummarizer is required to process new videos.")
        agent_notifier = self.get_notifier_for_agent(agent)
        if not dry_run and agent_notifier is None:
            raise RuntimeError(
                f"TelegramNotifier is required for agent '{agent.id}' "
                f"(env var: {agent.telegram_bot_token_env})."
            )

        for video in new_videos:
            try:
                logger.info(
                    "[%s] Processing new video: [%s] %s (%s)",
                    agent.id,
                    video.channel_name,
                    video.title,
                    video.url,
                )
                summary_body = self.summarizer.summarize(video, agent.summary)

                if dry_run:
                    preview = (
                        agent_notifier.format_video_message(
                            agent.telegram_channel_name, video, summary_body
                        )
                        if agent_notifier
                        else summary_body
                    )
                    logger.info(
                        "[%s] [DRY-RUN] Summary (%d chars):\n%s",
                        agent.id,
                        len(summary_body),
                        preview,
                    )
                    stats.videos_sent += 1
                else:
                    assert agent_notifier is not None
                    agent_notifier.send_video_summary(
                        telegram_channel_name=agent.telegram_channel_name,
                        video=video,
                        summary_body=summary_body,
                        chat_id=agent.telegram_chat_id,
                    )
                    self.state_store.mark_processed(agent.id, video, status="sent")
                    self.state_store.save()
                    stats.videos_sent += 1
                    # Brief pause to respect Telegram rate limits
                    time.sleep(1.0)
            except Exception as exc:
                err_msg = f"[{agent.id}] Failed video '{video.title}' ({video.video_id}): {exc}"
                logger.error(err_msg)
                stats.errors.append(err_msg)

        return stats

    def _maybe_send_daily_heartbeat(
        self,
        agent: AgentConfig,
        stats: RunStats,
        dry_run: bool = False,
        force: bool = False,
    ) -> None:
        """Send a once-per-day KST survival notification at or after heartbeat_hour_kst."""
        if self.heartbeat_hour_kst < 0 and not force:
            return
        kst = timezone(timedelta(hours=9))
        now_kst = datetime.now(kst)
        today_str = now_kst.strftime("%Y-%m-%d")

        if not force:
            if now_kst.hour < self.heartbeat_hour_kst:
                return
            if self.state_store.get_last_heartbeat_date(agent.id) == today_str:
                return

        agent_notifier = self.get_notifier_for_agent(agent)
        if not agent_notifier:
            return

        since_utc = datetime.now(timezone.utc) - timedelta(hours=24)
        sent_24h = self.state_store.count_sent_since(agent.id, since_utc)
        now_str = now_kst.strftime("%Y-%m-%d %H:%M KST")

        if dry_run:
            logger.info(
                "[%s] [DRY-RUN] Would send daily heartbeat (%s, channels=%d, sent_24h=%d)",
                agent.id,
                now_str,
                stats.channels_checked,
                sent_24h,
            )
            return

        try:
            agent_notifier.send_heartbeat(
                telegram_channel_name=agent.telegram_channel_name,
                channels_checked=stats.channels_checked,
                sent_last_24h=sent_24h,
                errors_count=len(stats.errors),
                now_kst_str=now_str,
                chat_id=agent.telegram_chat_id,
            )
            self.state_store.set_last_heartbeat_date(agent.id, today_str)
            self.state_store.save()
            logger.info("[%s] Sent daily heartbeat notification for %s.", agent.id, today_str)
        except Exception as exc:
            logger.error("[%s] Failed to send daily heartbeat: %s", agent.id, exc)

    def run(
        self,
        target_agent_id: Optional[str] = None,
        dry_run: bool = False,
        seed_only: bool = False,
        max_videos: Optional[int] = None,
        lookback_override: Optional[int] = None,
        force_heartbeat: bool = False,
    ) -> list[RunStats]:
        """Run all enabled domain agents (or a single specified agent)."""
        self.state_store.load()
        agents = self.load_agents(target_agent_id=target_agent_id)
        logger.info("Orchestrator starting run for %d agent(s).", len(agents))

        results: list[RunStats] = []
        for agent in agents:
            stats = self._run_single_agent(
                agent=agent,
                dry_run=dry_run,
                seed_only=seed_only,
                max_videos=max_videos,
                lookback_override=lookback_override,
            )
            results.append(stats)
            logger.info(
                "[%s] Done | channels=%d discovered=%d sent=%d seeded=%d skipped=%d errors=%d",
                stats.agent_id,
                stats.channels_checked,
                stats.videos_discovered,
                stats.videos_sent,
                stats.videos_seeded,
                stats.videos_skipped,
                len(stats.errors),
            )
            agent_notifier = self.get_notifier_for_agent(agent)
            if stats.errors and not dry_run and agent_notifier:
                agent_notifier.send_alert(
                    f"에이전트 '{agent.name}' 실행 중 {len(stats.errors)}건의 오류가 발생했습니다:\n"
                    + "\n".join(stats.errors[:5]),
                    chat_id=agent.telegram_chat_id,
                )
            if not seed_only:
                self._maybe_send_daily_heartbeat(
                    agent=agent,
                    stats=stats,
                    dry_run=dry_run,
                    force=force_heartbeat,
                )

        return results
