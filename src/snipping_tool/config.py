"""Configuration management for Snipping Tool."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "snipping-tool"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "screenshot": {
        "output_dir": str(Path.home() / "Pictures" / "SnippingTool"),
        "format": "png",          # png, jpeg, webp
        "quality": 92,            # 1-100 (for jpeg/webp)
        "quality": 95,            # 1-100 (for jpeg/webp)
        "filename_pattern": "Screenshot_%Y-%m-%d_%H-%M-%S",
        "auto_save": True,
        "auto_copy_clipboard": True,
        "show_preview": True,
        "show_notification": True,
        "include_cursor": False,
        "delay_seconds": 0,
    },
    "recording": {
        "output_dir": str(Path.home() / "Videos" / "SnippingTool"),
        "format": "mp4",          # mp4, mkv, webm, gif
        "fps": 30,                # 15, 24, 30, 60
        "quality": "medium",      # high, medium, fast
        "fps": 60,                # 15, 24, 30, 60
        "quality": "high",        # high, medium, fast
        "audio_mode": "none",     # none, mic, system, custom
        "audio_device": "default",
        "filename_pattern": "Recording_%Y-%m-%d_%H-%M-%S",
        "draw_mouse": True,
        "show_border": True,
        "show_notification": True,
        "delay_seconds": 3,
    },
    "shortcuts": {
        "open_app": "",
        "screenshot_area": "<Super><Shift>s",
        "screenshot_window": "",
        "screenshot_full": "",
        "record_area": "<Super><Shift>r",
        "record_window": "",
        "stop_recording": "<Super><Shift>x",
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = {}
    for key, val in base.items():
        if isinstance(val, dict) and isinstance(override.get(key), dict):
            result[key] = _deep_merge(val, override[key])
        elif key in override:
            result[key] = override[key]
        else:
            result[key] = val.copy() if isinstance(val, dict) else val
    for key, val in override.items():
        if key not in result:
            result[key] = val
    return result


def load_config() -> dict[str, Any]:
    """Load configuration from disk, merging with defaults."""
    if CONFIG_FILE.exists():
        try:
            with CONFIG_FILE.open("r", encoding="utf-8") as fh:
                user_cfg = json.load(fh)
            if isinstance(user_cfg, dict):
                return _deep_merge(DEFAULT_CONFIG, user_cfg)
        except (OSError, json.JSONDecodeError):
            pass
    return _deep_merge(DEFAULT_CONFIG, {})


def save_config(cfg: dict[str, Any]) -> None:
    """Persist configuration to disk."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with CONFIG_FILE.open("w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)


def ensure_output_dir(path_str: str) -> Path:
    """Ensure the configured output directory exists and return its Path."""
    path = Path(path_str).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path
