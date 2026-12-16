"""State persistence for tracking processed YouTube videos (Local JSON or GCP Cloud Storage)."""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.models import VideoItem

logger = logging.getLogger(__name__)


class BaseStateStore(ABC):
    """Abstract base class for tracking processed videos across runs."""

    def __init__(self) -> None:
        self._data: dict[str, dict[str, dict[str, Any]]] = {}
        self._loaded: bool = False

    @abstractmethod
    def load(self) -> None:
        """Load persisted state into memory."""

    @abstractmethod
    def save(self) -> None:
        """Persist in-memory state to storage."""

    def is_empty_for_agent(self, agent_id: str) -> bool:
        if not self._loaded:
            self.load()
        bucket = self._data.get(agent_id, {})
        return sum(1 for k in bucket if not k.startswith("_")) == 0

    def is_processed(self, agent_id: str, video_id: str) -> bool:
        if not self._loaded:
            self.load()
        return video_id in self._data.get(agent_id, {})

    def get_last_heartbeat_date(self, agent_id: str) -> str | None:
        if not self._loaded:
            self.load()
        meta = self._data.get(agent_id, {}).get("_meta", {})
        return meta.get("last_heartbeat_date") if isinstance(meta, dict) else None

    def set_last_heartbeat_date(self, agent_id: str, date_str: str) -> None:
        if not self._loaded:
            self.load()
        agent_bucket = self._data.setdefault(agent_id, {})
        meta = agent_bucket.setdefault("_meta", {})
        meta["last_heartbeat_date"] = date_str

    def count_sent_since(self, agent_id: str, since_utc: datetime) -> int:
        if not self._loaded:
            self.load()
        count = 0
        for key, item in self._data.get(agent_id, {}).items():
            if key.startswith("_") or not isinstance(item, dict):
                continue
            if item.get("status") != "sent":
                continue
            ts_raw = item.get("processed_at")
            if not ts_raw:
                continue
            try:
                ts = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts >= since_utc:
                    count += 1
            except ValueError:
                continue
        return count

    def mark_processed(
        self,
        agent_id: str,
        video: VideoItem,
        status: str = "sent",
    ) -> None:
        if not self._loaded:
            self.load()
        agent_bucket = self._data.setdefault(agent_id, {})
        agent_bucket[video.video_id] = {
            "title": video.title,
            "channel_name": video.channel_name,
            "published_at": video.published_at.isoformat(),
            "processed_at": datetime.now(timezone.utc).isoformat(),
            "status": status,
        }


class LocalJsonStateStore(BaseStateStore):
    """Local JSON file state store for development and local runs."""

    def __init__(self, file_path: str | Path = "data/processed_videos.json") -> None:
        super().__init__()
        self.file_path = Path(file_path)

    def load(self) -> None:
        if self.file_path.exists():
            try:
                raw = self.file_path.read_text(encoding="utf-8")
                self._data = json.loads(raw) if raw.strip() else {}
            except Exception as exc:
                logger.warning("Failed to read local state %s: %s", self.file_path, exc)
                self._data = {}
        else:
            self._data = {}
        self._loaded = True

    def save(self) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self.file_path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.debug("Saved state to local file %s", self.file_path)


class GcsJsonStateStore(BaseStateStore):
    """Google Cloud Storage JSON state store for stateless Cloud Run Jobs."""

    def __init__(
        self,
        bucket_name: str,
        blob_name: str = "state/processed_videos.json",
    ) -> None:
        super().__init__()
        from google.cloud import storage

        if not bucket_name:
            raise ValueError("GCS_STATE_BUCKET must be set when STATE_BACKEND=gcs")
        self.bucket_name = bucket_name
        self.blob_name = blob_name
        self._client = storage.Client()
        self._bucket = self._client.bucket(bucket_name)

    def load(self) -> None:
        blob = self._bucket.blob(self.blob_name)
        if blob.exists():
            try:
                raw = blob.download_as_text(encoding="utf-8")
                self._data = json.loads(raw) if raw.strip() else {}
            except Exception as exc:
                logger.warning(
                    "Failed to read GCS state gs://%s/%s: %s",
                    self.bucket_name,
                    self.blob_name,
                    exc,
                )
                self._data = {}
        else:
            logger.info(
                "No existing state at gs://%s/%s; starting fresh.",
                self.bucket_name,
                self.blob_name,
            )
            self._data = {}
        self._loaded = True

    def save(self) -> None:
        blob = self._bucket.blob(self.blob_name)
        payload = json.dumps(self._data, ensure_ascii=False, indent=2)
        blob.upload_from_string(payload, content_type="application/json")
        logger.info("Saved state to gs://%s/%s", self.bucket_name, self.blob_name)


def create_state_store(
    backend: str,
    local_path: str = "data/processed_videos.json",
    gcs_bucket: str = "",
    gcs_blob: str = "state/processed_videos.json",
) -> BaseStateStore:
    backend_norm = (backend or "local").strip().lower()
    if backend_norm == "gcs":
        return GcsJsonStateStore(bucket_name=gcs_bucket, blob_name=gcs_blob)
    return LocalJsonStateStore(file_path=local_path)
