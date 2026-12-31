"""Lightweight Gemini token usage logger (thread-safe JSONL + standardized log line)."""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

KST = timezone(timedelta(hours=9))
_LOCK = threading.Lock()
_DEFAULT_LOG_PATH = Path(__file__).resolve().parent.parent / "data" / "token_usage.jsonl"

logger = logging.getLogger(__name__)


def _to_int(val: Any) -> int:
    try:
        return int(val or 0)
    except (TypeError, ValueError):
        return 0


def extract_usage_from_response(response: Any) -> dict[str, int]:
    """Extract normalized token counts from google.genai GenerateContentResponse."""
    meta = getattr(response, "usage_metadata", None)
    if meta is None:
        return {"prompt_tokens": 0, "candidates_tokens": 0, "thoughts_tokens": 0, "cached_tokens": 0, "total_tokens": 0}

    prompt = _to_int(getattr(meta, "prompt_token_count", 0))
    candidates = _to_int(getattr(meta, "candidates_token_count", 0))
    thoughts = _to_int(getattr(meta, "thoughts_token_count", 0))
    cached = _to_int(getattr(meta, "cached_content_token_count", 0))
    total = _to_int(getattr(meta, "total_token_count", 0))
    if total == 0:
        total = prompt + candidates + thoughts

    return {
        "prompt_tokens": prompt,
        "candidates_tokens": candidates,
        "thoughts_tokens": thoughts,
        "cached_tokens": cached,
        "total_tokens": total,
    }


def record_token_usage(
    *,
    project: str,
    stage: str,
    model: str,
    response: Any,
    input_mode: str = "text",
    log_path: Path | None = None,
) -> dict[str, Any]:
    """Extract usage_metadata from SDK response, log it, and append to JSONL."""
    usage = extract_usage_from_response(response)
    now = datetime.now(KST)
    iso = now.isocalendar()
    entry: dict[str, Any] = {
        "ts": now.isoformat(timespec="seconds"),
        "week": f"{iso.year}-W{iso.week:02d}",
        "project": project,
        "stage": stage,
        "model": model,
        "input_mode": input_mode,
        "prompt_tokens": usage["prompt_tokens"],
        "candidates_tokens": usage["candidates_tokens"],
        "thoughts_tokens": usage["thoughts_tokens"],
        "cached_tokens": usage["cached_tokens"],
        "total_tokens": usage["total_tokens"],
    }
    logger.info(
        "[TOKEN_USAGE] project=%s week=%s stage=%s model=%s mode=%s "
        "prompt=%d candidates=%d thoughts=%d cached=%d total=%d",
        project,
        entry["week"],
        stage,
        model,
        input_mode,
        entry["prompt_tokens"],
        entry["candidates_tokens"],
        entry["thoughts_tokens"],
        entry["cached_tokens"],
        entry["total_tokens"],
    )
    target = log_path or _DEFAULT_LOG_PATH
    try:
        with _LOCK:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return entry
