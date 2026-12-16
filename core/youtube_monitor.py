"""YouTube channel monitor using YouTube Data API v3 (primary) with resilient RSS fallback."""

from __future__ import annotations

import logging
import random
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

from core.models import ChannelConfig, VideoItem

logger = logging.getLogger(__name__)

ATOM_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
}

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"
SHORTS_TAG_RE = re.compile(r"#shorts?\b", flags=re.IGNORECASE)
# YouTube extended vertical Shorts max length from 60s to 180s (3 min) in Oct 2024.
SHORTS_PROBE_MAX_SECONDS = 190


def has_shorts_metadata(title: str = "", description: str = "", url: str = "") -> bool:
    """Quick metadata check for explicit YouTube Shorts URL or #short/#shorts tags."""
    if "/shorts/" in (url or "").lower():
        return True
    if SHORTS_TAG_RE.search(title or "") or SHORTS_TAG_RE.search(description or ""):
        return True
    return False


def is_vertical_short(video_id: str, timeout_seconds: float = 8.0) -> bool:
    """Definitively detect whether a video is a vertical YouTube Short.

    YouTube's `/shorts/{video_id}` endpoint returns HTTP 200 for vertical Shorts
    (including 60s–180s Shorts) and HTTP 303 redirecting to `/watch?v=...` for
    regular horizontal videos.
    """
    if not video_id:
        return False
    url = f"https://www.youtube.com/shorts/{video_id}"
    try:
        with httpx.Client(
            timeout=timeout_seconds,
            headers=DEFAULT_HEADERS,
            follow_redirects=False,
        ) as client:
            resp = client.head(url)
            if resp.status_code == 405:
                resp = client.get(url)
        return resp.status_code == 200
    except Exception as exc:
        logger.debug("Shorts probe failed for %s (%s); assuming non-Short.", video_id, exc)
        return False


def detect_vertical_shorts(
    video_ids: list[str],
    max_workers: int = 8,
    timeout_seconds: float = 8.0,
) -> set[str]:
    """Concurrently probe a batch of video IDs and return the subset that are vertical Shorts."""
    unique_ids = list(dict.fromkeys(vid for vid in video_ids if vid))
    if not unique_ids:
        return set()
    shorts_found: set[str] = set()
    with ThreadPoolExecutor(max_workers=min(max_workers, len(unique_ids))) as executor:
        future_map = {
            executor.submit(is_vertical_short, vid, timeout_seconds): vid
            for vid in unique_ids
        }
        for future in as_completed(future_map):
            vid = future_map[future]
            try:
                if future.result():
                    shorts_found.add(vid)
            except Exception:
                continue
    return shorts_found


def _parse_iso8601_duration_seconds(duration: str) -> Optional[int]:
    """Parse ISO 8601 duration (e.g., 'PT1H2M30S', 'PT45S') into total seconds."""
    if not duration:
        return None
    match = re.fullmatch(
        r"P(?:(?P<days>\d+)D)?T?(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?",
        duration.strip(),
    )
    if not match:
        return None
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


class YouTubeMonitor:
    """Monitors YouTube channels via YouTube Data API v3 (primary) or RSS feeds (fallback)."""

    def __init__(
        self,
        youtube_api_key: Optional[str] = None,
        timeout_seconds: float = 20.0,
        max_retries: int = 3,
        shorts_max_seconds: int = 65,
    ) -> None:
        clean_key = (youtube_api_key or "").strip()
        self.youtube_api_key = (
            clean_key if clean_key and clean_key != "your_youtube_api_key_here" else None
        )
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.shorts_max_seconds = shorts_max_seconds

    def _get_with_retry(
        self,
        url: str,
        params: Optional[dict] = None,
        headers: Optional[dict] = None,
    ) -> httpx.Response:
        """Execute an HTTP GET with exponential backoff retry on 429/5xx errors."""
        last_exc: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 1):
            try:
                with httpx.Client(
                    timeout=self.timeout_seconds,
                    headers=headers,
                    follow_redirects=True,
                ) as client:
                    resp = client.get(url, params=params)
                if resp.status_code in RETRYABLE_STATUS_CODES:
                    if attempt < self.max_retries:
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

    def resolve_channel_id(self, handle: str) -> str:
        """Resolve a YouTube @handle to its UC... channel ID."""
        clean_handle = handle.strip()
        if not clean_handle.startswith("@"):
            clean_handle = f"@{clean_handle}"
        url = f"https://www.youtube.com/{clean_handle}"
        resp = self._get_with_retry(url, headers=DEFAULT_HEADERS)
        html = resp.text
        match = re.search(r'"externalId":"(UC[\w-]+)"', html) or re.search(
            r'"channelId":"(UC[\w-]+)"', html
        )
        if not match:
            raise ValueError(f"Could not resolve channel_id for handle: {handle}")
        return match.group(1)

    def _resolve_channel_id_for_config(self, channel: ChannelConfig) -> str:
        if channel.channel_id:
            return channel.channel_id
        if channel.handle:
            return self.resolve_channel_id(channel.handle)
        raise ValueError(f"Channel '{channel.name}' requires channel_id, playlist_id, or handle.")

    @staticmethod
    def _matches_title_filters(title: str, channel: ChannelConfig) -> bool:
        if channel.title_include_patterns:
            if not any(
                re.search(pattern, title, flags=re.IGNORECASE)
                for pattern in channel.title_include_patterns
            ):
                return False
        if channel.title_exclude_patterns:
            if any(
                re.search(pattern, title, flags=re.IGNORECASE)
                for pattern in channel.title_exclude_patterns
            ):
                return False
        return True

    def _fetch_video_durations(self, video_ids: list[str]) -> dict[str, int]:
        """Batch-fetch video durations in seconds via YouTube Data API v3 (1 quota unit)."""
        if not video_ids or not self.youtube_api_key:
            return {}
        durations: dict[str, int] = {}
        # YouTube API supports up to 50 IDs per request
        for i in range(0, len(video_ids), 50):
            batch = video_ids[i : i + 50]
            resp = self._get_with_retry(
                f"{YOUTUBE_API_BASE}/videos",
                params={
                    "part": "contentDetails",
                    "id": ",".join(batch),
                    "key": self.youtube_api_key,
                },
            )
            payload = resp.json()
            for item in payload.get("items", []):
                vid = item.get("id")
                dur_str = item.get("contentDetails", {}).get("duration", "")
                sec = _parse_iso8601_duration_seconds(dur_str)
                if vid and sec is not None:
                    durations[vid] = sec
        return durations

    def _fetch_via_youtube_api(
        self,
        channel: ChannelConfig,
        lookback_hours: int,
        published_after: datetime | None = None,
    ) -> list[VideoItem]:
        """Fetch recent videos using YouTube Data API v3 playlistItems.list (1 quota unit)."""
        if channel.playlist_id:
            playlist_id = channel.playlist_id
            resolved_channel_id = channel.channel_id or channel.playlist_id
        else:
            resolved_channel_id = self._resolve_channel_id_for_config(channel)
            if resolved_channel_id.startswith("UC"):
                playlist_id = "UU" + resolved_channel_id[2:]
            else:
                raise ValueError(f"Unexpected channel_id format: {resolved_channel_id}")

        resp = self._get_with_retry(
            f"{YOUTUBE_API_BASE}/playlistItems",
            params={
                "part": "snippet,contentDetails",
                "playlistId": playlist_id,
                "maxResults": 15,
                "key": self.youtube_api_key,
            },
        )
        data = resp.json()

        cutoff: datetime | None = None
        if published_after is not None:
            cutoff = published_after.astimezone(timezone.utc)
        elif lookback_hours > 0:
            cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)

        candidates: list[VideoItem] = []
        for item in data.get("items", []):
            snippet = item.get("snippet", {})
            content_details = item.get("contentDetails", {})
            video_id = (
                content_details.get("videoId")
                or snippet.get("resourceId", {}).get("videoId")
                or ""
            ).strip()
            title = (snippet.get("title") or "").strip()
            published_raw = (
                content_details.get("videoPublishedAt")
                or snippet.get("publishedAt")
                or ""
            ).strip()
            description = (snippet.get("description") or "").strip()

            if not video_id or not title or not published_raw:
                continue
            if title in {"Private video", "Deleted video"}:
                continue

            published_at = datetime.fromisoformat(published_raw.replace("Z", "+00:00"))
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)

            if cutoff is not None and published_at < cutoff:
                continue

            if not self._matches_title_filters(title, channel):
                continue

            if channel.exclude_shorts and has_shorts_metadata(
                title=title, description=description
            ):
                logger.debug("Skipping YouTube Short (tag): %s", title)
                continue

            candidates.append(
                VideoItem(
                    video_id=video_id,
                    title=title,
                    url=f"https://www.youtube.com/watch?v={video_id}",
                    channel_name=channel.name,
                    channel_id=resolved_channel_id,
                    published_at=published_at,
                    description=description,
                )
            )

        # Exclude vertical YouTube Shorts (up to 3 min) & short-form clips (<= 65s)
        if channel.exclude_shorts and candidates:
            durations = self._fetch_video_durations([v.video_id for v in candidates])
            probe_ids = [
                v.video_id
                for v in candidates
                if durations.get(v.video_id) is None
                or self.shorts_max_seconds < durations[v.video_id] <= SHORTS_PROBE_MAX_SECONDS
            ]
            vertical_shorts = detect_vertical_shorts(probe_ids)

            filtered: list[VideoItem] = []
            for video in candidates:
                sec = durations.get(video.video_id)
                if sec is not None and 0 < sec <= self.shorts_max_seconds:
                    logger.debug(
                        "Skipping YouTube Short (%ds <= %ds): %s",
                        sec,
                        self.shorts_max_seconds,
                        video.title,
                    )
                    continue
                if video.video_id in vertical_shorts:
                    logger.info(
                        "Skipping vertical YouTube Short (%ss): [%s] %s",
                        sec if sec is not None else "?",
                        channel.name,
                        video.title,
                    )
                    continue
                filtered.append(video)
            candidates = filtered

        candidates.sort(key=lambda v: v.published_at)
        logger.info(
            "Channel '%s' [API v3]: found %d matching video(s) (lookback=%sh)",
            channel.name,
            len(candidates),
            lookback_hours,
        )
        return candidates

    def _fetch_via_rss(
        self,
        channel: ChannelConfig,
        lookback_hours: int,
        published_after: datetime | None = None,
    ) -> list[VideoItem]:
        """Fallback: fetch recent videos from official YouTube RSS feed with retry."""
        if channel.playlist_id:
            feed_url = f"https://www.youtube.com/feeds/videos.xml?playlist_id={channel.playlist_id}"
            resolved_channel_id = channel.channel_id or channel.playlist_id
        else:
            resolved_channel_id = self._resolve_channel_id_for_config(channel)
            feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={resolved_channel_id}"

        logger.debug("Fetching RSS feed for %s: %s", channel.name, feed_url)
        resp = self._get_with_retry(feed_url, headers=DEFAULT_HEADERS)
        root = ET.fromstring(resp.content)
        entries = root.findall("atom:entry", ATOM_NS)

        cutoff: datetime | None = None
        if published_after is not None:
            cutoff = published_after.astimezone(timezone.utc)
        elif lookback_hours > 0:
            cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)

        videos: list[VideoItem] = []
        for entry in entries:
            video_id_el = entry.find("yt:videoId", ATOM_NS)
            title_el = entry.find("atom:title", ATOM_NS)
            published_el = entry.find("atom:published", ATOM_NS)
            link_el = entry.find("atom:link", ATOM_NS)
            desc_el = entry.find("media:group/media:description", ATOM_NS)

            if video_id_el is None or title_el is None or published_el is None:
                continue

            video_id = (video_id_el.text or "").strip()
            title = (title_el.text or "").strip()
            published_raw = (published_el.text or "").strip()
            if not video_id or not title or not published_raw:
                continue

            published_at = datetime.fromisoformat(published_raw.replace("Z", "+00:00"))
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)

            if cutoff is not None and published_at < cutoff:
                continue

            if not self._matches_title_filters(title, channel):
                continue

            url = (
                link_el.attrib.get("href")
                if link_el is not None and "href" in link_el.attrib
                else f"https://www.youtube.com/watch?v={video_id}"
            )
            description = (desc_el.text or "").strip() if desc_el is not None else ""

            if channel.exclude_shorts and has_shorts_metadata(
                title=title, description=description, url=url
            ):
                logger.debug("Skipping YouTube Short (RSS tag/url): %s (%s)", title, url)
                continue

            videos.append(
                VideoItem(
                    video_id=video_id,
                    title=title,
                    url=url,
                    channel_name=channel.name,
                    channel_id=resolved_channel_id,
                    published_at=published_at,
                    description=description,
                )
            )

        if channel.exclude_shorts and videos:
            vertical_shorts = detect_vertical_shorts([v.video_id for v in videos])
            if vertical_shorts:
                videos = [
                    v for v in videos if v.video_id not in vertical_shorts
                ]

        videos.sort(key=lambda v: v.published_at)
        logger.info(
            "Channel '%s' [RSS]: found %d matching video(s) (lookback=%sh)",
            channel.name,
            len(videos),
            lookback_hours,
        )
        return videos

    def fetch_recent_videos(
        self,
        channel: ChannelConfig,
        lookback_hours: int = 48,
        published_after: datetime | None = None,
    ) -> list[VideoItem]:
        """Fetch recent videos (API v3 primary when key is configured, RSS fallback)."""
        if not channel.enabled:
            return []

        if self.youtube_api_key:
            try:
                return self._fetch_via_youtube_api(
                    channel,
                    lookback_hours=lookback_hours,
                    published_after=published_after,
                )
            except Exception as exc:
                logger.warning(
                    "YouTube Data API v3 failed for '%s' (%s); falling back to RSS.",
                    channel.name,
                    exc,
                )

        return self._fetch_via_rss(
            channel,
            lookback_hours=lookback_hours,
            published_after=published_after,
        )
