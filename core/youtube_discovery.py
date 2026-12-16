"""Authority-first YouTube discovery engine (view-count & subscriber-count agnostic)."""

from __future__ import annotations

import logging
import random
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

from core.editorial_models import (
    AuthorityChannelConfig,
    DiscoveredVideo,
    SearchQueryConfig,
    SectionAgentConfig,
)
from core.youtube_monitor import (
    RETRYABLE_STATUS_CODES,
    SHORTS_PROBE_MAX_SECONDS,
    YOUTUBE_API_BASE,
    _parse_iso8601_duration_seconds,
    detect_vertical_shorts,
    has_shorts_metadata,
)

logger = logging.getLogger(__name__)

# Filter out obvious secondary reaction/summary/clickbait re-upload videos when discovered via search
SECONDARY_COMMENTARY_RE = re.compile(
    r"\b(reacts?\s+to|reaction|explained\s+in\s+\d+|summary\s+of|clipz|motivation|truthbombs?)\b|"
    r"(리액션|반응\s*영상|요약\s*정리|폭락\s*경고|대폭락|떡상|충격\s*발언)",
    flags=re.IGNORECASE,
)


class YouTubeDiscoveryEngine:
    """Discovers YouTube videos strictly from authoritative channels or named speaker appearances.

    Deliberately ignores view counts and subscriber counts when selecting and ranking candidates.
    """

    def __init__(
        self,
        youtube_api_key: str,
        timeout_seconds: float = 20.0,
        max_retries: int = 3,
        shorts_max_seconds: int = 65,
    ) -> None:
        clean_key = (youtube_api_key or "").strip()
        if not clean_key or clean_key == "your_youtube_api_key_here":
            raise ValueError("Valid YOUTUBE_API_KEY is required for discovery.")
        self.youtube_api_key = clean_key
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.shorts_max_seconds = shorts_max_seconds

    def _get_with_retry(
        self,
        url: str,
        params: Optional[dict] = None,
    ) -> httpx.Response:
        last_exc: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 1):
            try:
                with httpx.Client(
                    timeout=self.timeout_seconds,
                    follow_redirects=True,
                ) as client:
                    resp = client.get(url, params=params)
                if resp.status_code in RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                    delay = (2 ** attempt) + random.uniform(0.2, 1.0)
                    logger.warning(
                        "HTTP %s for %s (attempt %d/%d); retrying in %.1fs...",
                        resp.status_code,
                        url,
                        attempt,
                        self.max_retries,
                        delay,
                    )
                    time.sleep(delay)
                    continue
                resp.raise_for_status()
                return resp
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    delay = (2 ** attempt) + random.uniform(0.2, 1.0)
                    logger.warning(
                        "Network error for %s (attempt %d/%d): %s; retrying in %.1fs...",
                        url,
                        attempt,
                        self.max_retries,
                        exc,
                        delay,
                    )
                    time.sleep(delay)
                    continue
                raise
        if last_exc:
            raise last_exc
        raise RuntimeError(f"Failed GET {url} after {self.max_retries} attempts")

    def _fetch_authority_channel_ids(
        self,
        ch: AuthorityChannelConfig,
        published_after: datetime,
    ) -> list[tuple[str, str, str]]:
        """Fetch recent video IDs from an authoritative channel's uploads playlist (1 quota unit)."""
        if not ch.channel_id.startswith("UC"):
            return []
        playlist_id = "UU" + ch.channel_id[2:]
        resp = self._get_with_retry(
            f"{YOUTUBE_API_BASE}/playlistItems",
            params={
                "part": "snippet,contentDetails",
                "playlistId": playlist_id,
                "maxResults": max(6, ch.max_videos * 3),
                "key": self.youtube_api_key,
            },
        )
        payload = resp.json()
        results: list[tuple[str, str, str]] = []
        label = ch.speaker_label or ch.name
        for item in payload.get("items", []):
            snippet = item.get("snippet", {})
            content = item.get("contentDetails", {})
            vid = (
                content.get("videoId")
                or snippet.get("resourceId", {}).get("videoId")
                or ""
            ).strip()
            pub_raw = (
                content.get("videoPublishedAt")
                or snippet.get("publishedAt")
                or ""
            ).strip()
            if not vid or not pub_raw:
                continue
            try:
                pub_dt = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                if pub_dt.tzinfo is None:
                    pub_dt = pub_dt.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if pub_dt < published_after:
                continue
            results.append((vid, "authority_channel", label))
            if len(results) >= ch.max_videos:
                break
        return results

    def _search_speaker_videos(
        self,
        query_cfg: SearchQueryConfig,
        published_after: datetime,
    ) -> list[tuple[str, str, str]]:
        """Run YouTube search.list targeting authoritative speaker appearances."""
        params = {
            "part": "snippet",
            "type": "video",
            "q": query_cfg.query,
            "order": query_cfg.order,
            "maxResults": max(1, min(query_cfg.max_results, 25)),
            "publishedAfter": published_after.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "relevanceLanguage": query_cfg.language,
            "safeSearch": "moderate",
            "key": self.youtube_api_key,
        }
        resp = self._get_with_retry(f"{YOUTUBE_API_BASE}/search", params=params)
        payload = resp.json()
        results: list[tuple[str, str, str]] = []
        for item in payload.get("items", []):
            vid = (item.get("id", {}).get("videoId") or "").strip()
            if vid:
                results.append((vid, "speaker_search", query_cfg.query))
        return results

    def _enrich_videos(
        self,
        video_sources: dict[str, tuple[str, str]],
    ) -> list[DiscoveredVideo]:
        """Batch-fetch full metadata, duration, and statistics via videos.list."""
        video_ids = list(video_sources.keys())
        if not video_ids:
            return []

        enriched: list[DiscoveredVideo] = []
        for i in range(0, len(video_ids), 50):
            batch = video_ids[i : i + 50]
            resp = self._get_with_retry(
                f"{YOUTUBE_API_BASE}/videos",
                params={
                    "part": "snippet,contentDetails,statistics",
                    "id": ",".join(batch),
                    "key": self.youtube_api_key,
                },
            )
            payload = resp.json()
            for item in payload.get("items", []):
                vid = (item.get("id") or "").strip()
                snippet = item.get("snippet", {})
                content = item.get("contentDetails", {})
                stats = item.get("statistics", {})

                title = (snippet.get("title") or "").strip()
                channel_name = (snippet.get("channelTitle") or "").strip()
                channel_id = (snippet.get("channelId") or "").strip()
                pub_raw = (snippet.get("publishedAt") or "").strip()
                description = (snippet.get("description") or "").strip()
                live_status = (snippet.get("liveBroadcastContent") or "none").lower()

                if not vid or not title or not pub_raw:
                    continue
                if title in {"Private video", "Deleted video"}:
                    continue
                if live_status in {"upcoming", "live"}:
                    continue

                try:
                    published_at = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                    if published_at.tzinfo is None:
                        published_at = published_at.replace(tzinfo=timezone.utc)
                except ValueError:
                    continue

                duration_sec = _parse_iso8601_duration_seconds(
                    content.get("duration", "")
                ) or 0
                view_count = int(stats.get("viewCount") or 0)
                like_count = int(stats.get("likeCount") or 0)
                comment_count = int(stats.get("commentCount") or 0)

                source, query_label = video_sources.get(vid, ("speaker_search", ""))
                enriched.append(
                    DiscoveredVideo(
                        video_id=vid,
                        title=title,
                        url=f"https://www.youtube.com/watch?v={vid}",
                        channel_name=channel_name,
                        channel_id=channel_id,
                        published_at=published_at,
                        description=description[:1500],
                        duration_seconds=duration_sec,
                        view_count=view_count,
                        like_count=like_count,
                        comment_count=comment_count,
                        discovery_source=source,
                        discovery_query=query_label,
                    )
                )
        return enriched

    @staticmethod
    def _match_authority_speaker(
        video: DiscoveredVideo,
        speakers: list[str],
    ) -> Optional[str]:
        """Return the matched authoritative speaker name if they appear in the video title."""
        title_lower = video.title.lower()
        for sp in speakers:
            clean = sp.strip()
            if not clean:
                continue
            if clean.lower() in title_lower:
                return clean
        return None

    def discover_for_section(
        self,
        section: SectionAgentConfig,
        days: int = 7,
        published_after: datetime | None = None,
    ) -> list[DiscoveredVideo]:
        """Discover authority-verified, non-Short candidate videos for a section agent."""
        if published_after is not None:
            published_after = published_after.astimezone(timezone.utc)
        else:
            published_after = datetime.now(timezone.utc) - timedelta(days=max(1, days))
        video_sources: dict[str, tuple[str, str]] = {}
        auth_channel_map: dict[str, AuthorityChannelConfig] = {
            ch.channel_id: ch for ch in section.authority_channels
        }

        # 1. Primary: Official authoritative speaker / institution channels
        for ch in section.authority_channels:
            try:
                hits = self._fetch_authority_channel_ids(ch, published_after=published_after)
                for vid, src, label in hits:
                    if vid not in video_sources:
                        video_sources[vid] = (src, label)
            except Exception as exc:
                logger.warning(
                    "[%s] Authority channel '%s' failed: %s",
                    section.id,
                    ch.name,
                    exc,
                )

        # 2. Secondary: Speaker-targeted search (for authoritative speakers appearing on interviews/talks)
        for q_cfg in section.search_queries:
            try:
                hits = self._search_speaker_videos(q_cfg, published_after=published_after)
                for vid, src, label in hits:
                    if vid not in video_sources:
                        video_sources[vid] = (src, label)
            except Exception as exc:
                logger.warning(
                    "[%s] Speaker search '%s' failed: %s",
                    section.id,
                    q_cfg.query,
                    exc,
                )

        if not video_sources:
            logger.warning("[%s] No candidate videos discovered.", section.id)
            return []

        enriched = self._enrich_videos(video_sources)

        # 3. Strict authority gate + Shorts & duration pre-filtering
        min_dur = max(self.shorts_max_seconds + 1, section.min_duration_seconds)
        prelim: list[DiscoveredVideo] = []
        rejected_unverified = 0

        for v in enriched:
            if v.published_at < published_after:
                continue
            if v.duration_seconds < min_dur:
                continue
            if has_shorts_metadata(title=v.title, description=v.description, url=v.url):
                continue

            if v.channel_id in auth_channel_map:
                ch_cfg = auth_channel_map[v.channel_id]
                v.authority_type = "authority_channel"
                v.authority_match = f"권위 채널: {ch_cfg.speaker_label or ch_cfg.name}"
                prelim.append(v)
                continue

            matched_speaker = self._match_authority_speaker(v, section.authority_speakers)
            if matched_speaker:
                if SECONDARY_COMMENTARY_RE.search(v.title) or SECONDARY_COMMENTARY_RE.search(v.channel_name):
                    rejected_unverified += 1
                    continue
                v.authority_type = "speaker_appearance"
                v.authority_match = f"권위 연사 출연: {matched_speaker}"
                prelim.append(v)
                continue

            if section.require_authority_match:
                rejected_unverified += 1
                continue

            v.authority_type = "unverified"
            v.authority_match = "미검증 채널"
            prelim.append(v)

        # 4. Definitively probe any candidate within Shorts max length (<= 190s)
        probe_ids = [
            v.video_id for v in prelim if v.duration_seconds <= SHORTS_PROBE_MAX_SECONDS
        ]
        vertical_shorts = detect_vertical_shorts(probe_ids)
        filtered = [v for v in prelim if v.video_id not in vertical_shorts]
        if vertical_shorts:
            logger.info(
                "[%s] Excluded %d vertical YouTube Short(s) via /shorts probe.",
                section.id,
                len(vertical_shorts),
            )

        # 5. Authority-first & recency-based ranking (ZERO view-count / subscriber bias!)
        def _authority_rank(v: DiscoveredVideo) -> tuple[int, float, int]:
            auth_priority = 2 if v.authority_type == "authority_channel" else 1
            # Prefer substantive discussions (10~90 min) slightly over 4-min snippets
            depth_bonus = 1 if 600 <= v.duration_seconds <= 5400 else 0
            return (auth_priority, v.published_at.timestamp(), depth_bonus)

        filtered.sort(key=_authority_rank, reverse=True)
        capped = filtered[: section.max_candidates]

        logger.info(
            "[%s] Discovered %d raw -> %d unverified/non-authority blocked -> %d authority-verified -> %d candidates passed to agent.",
            section.id,
            len(video_sources),
            rejected_unverified,
            len(filtered),
            len(capped),
        )
        return capped
