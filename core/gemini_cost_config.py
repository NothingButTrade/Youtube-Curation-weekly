"""Shared Gemini token-optimization helpers for Youtube-Curation-weekly.

Applies:
- Low frame rate (default 0.1 FPS = 1 frame / 10 sec) and max duration cap (default 1800s = 30 min)
  via `types.VideoMetadata` on YouTube URL video inputs.
- `MEDIA_RESOLUTION_LOW` on video summarization calls.
- `ThinkingConfig(thinking_budget=0)` for routine extraction/selection/summary calls only
  (Editor-in-Chief agents keep full reasoning on the higher-tier `GEMINI_EDITOR_MODEL`).
"""

from __future__ import annotations

import os
from typing import Any

from google.genai import types


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def build_youtube_video_part(url: str) -> Any:
    """Build a YouTube video Part with low FPS & optional duration cap to cut multimodal tokens."""
    fps = _env_float("YOUTUBE_VIDEO_FPS", 0.1)
    max_seconds = _env_int("YOUTUBE_MAX_VIDEO_SECONDS", 1800)

    vm_cls = getattr(types, "VideoMetadata", None)
    fd_cls = getattr(types, "FileData", None)
    if vm_cls is not None and fd_cls is not None:
        vm_kwargs: dict[str, Any] = {}
        if fps > 0:
            vm_kwargs["fps"] = fps
        if max_seconds > 0:
            vm_kwargs["end_offset"] = f"{max_seconds}s"
        try:
            return types.Part(
                file_data=fd_cls(file_uri=url, mime_type="video/*"),
                video_metadata=vm_cls(**vm_kwargs) if vm_kwargs else None,
            )
        except Exception:
            pass
    return types.Part.from_uri(file_uri=url, mime_type="video/*")


def get_low_media_resolution() -> Any | None:
    """Return MEDIA_RESOLUTION_LOW enum if supported by installed google-genai SDK."""
    mode = os.getenv("VIDEO_MEDIA_RESOLUTION", "LOW").strip().upper()
    if mode in ("", "DEFAULT", "NONE"):
        return None
    mr_enum = getattr(types, "MediaResolution", None)
    if mr_enum is None:
        return None
    return getattr(mr_enum, f"MEDIA_RESOLUTION_{mode}", None)


def get_routine_thinking_config() -> Any | None:
    """Return ThinkingConfig(thinking_budget=0) for routine summary/extraction calls."""
    budget = _env_int("ROUTINE_THINKING_BUDGET", 0)
    if budget < 0:
        return None
    tc_cls = getattr(types, "ThinkingConfig", None)
    if tc_cls is None:
        return None
    try:
        return tc_cls(thinking_budget=budget)
    except Exception:
        return None


def get_editor_model(fallback: str = "gemini-2.5-flash") -> str:
    """Return higher-tier Editor-in-Chief model (defaults to GEMINI_EDITOR_MODEL -> GEMINI_MODEL)."""
    return (
        os.getenv("GEMINI_EDITOR_MODEL", "").strip()
        or os.getenv("GEMINI_MODEL", "").strip()
        or fallback
    )


def routine_generate_config(**kwargs: Any) -> types.GenerateContentConfig:
    """Build GenerateContentConfig with routine thinking_budget=0 (and optional low media_resolution)."""
    use_low_res = bool(kwargs.pop("low_media_resolution", False))
    tc = get_routine_thinking_config()
    if tc is not None and "thinking_config" not in kwargs:
        kwargs["thinking_config"] = tc
    if use_low_res and "media_resolution" not in kwargs:
        mr = get_low_media_resolution()
        if mr is not None:
            kwargs["media_resolution"] = mr
    return types.GenerateContentConfig(**kwargs)
