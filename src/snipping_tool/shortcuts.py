"""Cinnamon (Linux Mint) global custom keyboard shortcut integration via gsettings."""

from __future__ import annotations

import ast
import shutil
import subprocess
from typing import Any

CINNAMON_SCHEMA = "org.cinnamon.desktop.keybindings"
CINNAMON_CUSTOM_SCHEMA = "org.cinnamon.desktop.keybindings.custom-keybinding"
CINNAMON_CUSTOM_PATH = "/org/cinnamon/desktop/keybindings/custom-keybindings"

SHORTCUT_ACTIONS: list[dict[str, str]] = [
    {
        "key": "open_app",
        "id": "snipping-tool-open",
        "name": "Snappy Tool - Open App",
        "desc": "Launch the main Snappy Tool window",
        "command": "snipping-tool",
    },
    {
        "key": "screenshot_area",
        "id": "snipping-tool-ss-area",
        "name": "Snappy Tool - Region Screenshot",
        "desc": "Drag to capture a specific screen region",
        "command": "snipping-tool --screenshot-area",
    },
    {
        "key": "screenshot_window",
        "id": "snipping-tool-ss-window",
        "name": "Snappy Tool - Window Screenshot",
        "desc": "Click any window to capture it",
        "command": "snipping-tool --screenshot-window",
    },
    {
        "key": "screenshot_full",
        "id": "snipping-tool-ss-full",
        "name": "Snappy Tool - Full Screen Screenshot",
        "desc": "Capture the entire display immediately",
        "command": "snipping-tool --screenshot-full",
    },
    {
        "key": "record_area",
        "id": "snipping-tool-rec-area",
        "name": "Snappy Tool - Record Region",
        "desc": "Drag to record video of a specific region",
        "command": "snipping-tool --record-area",
    },
    {
        "key": "record_window",
        "id": "snipping-tool-rec-window",
        "name": "Snappy Tool - Record Window",
        "desc": "Click any window to record it",
        "command": "snipping-tool --record-window",
    },
    {
        "key": "stop_recording",
        "id": "snipping-tool-stop-rec",
        "name": "Snappy Tool - Stop Recording",
        "desc": "Stop the active screen recording",
        "command": "snipping-tool --stop-recording",
    },
]


def is_cinnamon_supported() -> bool:
    """Check if gsettings and Cinnamon keybindings schema are available."""
    if not shutil.which("gsettings"):
        return False
    res = subprocess.run(
        ["gsettings", "list-schemas"],
        capture_output=True,
        text=True,
        check=False,
    )
    return CINNAMON_SCHEMA in res.stdout.splitlines()


def _gsettings_get(schema_with_path: str, key: str) -> str:
    res = subprocess.run(
        ["gsettings", "get", schema_with_path, key],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.stdout.strip()


def _gsettings_set(schema_with_path: str, key: str, value: str) -> bool:
    res = subprocess.run(
        ["gsettings", "set", schema_with_path, key, value],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0


def _parse_gvariant_str_list(raw: str) -> list[str]:
    cleaned = raw.strip()
    if cleaned.startswith("@as "):
        cleaned = cleaned[4:].strip()
    if not cleaned:
        return []
    try:
        parsed = ast.literal_eval(cleaned)
        if isinstance(parsed, list):
            return [str(x) for x in parsed]
    except (ValueError, SyntaxError):
        pass
    return []


def _format_gvariant_str_list(items: list[str]) -> str:
    if not items:
        return "@as []"
    escaped = [item.replace("\\", "\\\\").replace("'", "\\'") for item in items]
    return "[" + ", ".join(f"'{item}'" for item in escaped) + "]"


def _format_gvariant_str(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


def has_managed_cinnamon_shortcuts() -> bool:
    """Return True if at least one snipping-tool shortcut is registered in Cinnamon."""
    if not is_cinnamon_supported():
        return False
    raw_list = _gsettings_get(CINNAMON_SCHEMA, "custom-list")
    custom_list = _parse_gvariant_str_list(raw_list)
    managed_ids = {action["id"] for action in SHORTCUT_ACTIONS}
    return any(cid in managed_ids for cid in custom_list)


def apply_cinnamon_shortcuts(
    shortcuts_cfg: dict[str, Any],
    executable_prefix: str = "snipping-tool",
) -> tuple[bool, str]:
    """Register or remove Snipping Tool custom shortcuts in Cinnamon gsettings."""
    if not is_cinnamon_supported():
        return (
            False,
            "Cinnamon desktop or gsettings not detected. "
            "Shortcuts were saved to local configuration only.",
        )

    raw_list = _gsettings_get(CINNAMON_SCHEMA, "custom-list")
    custom_list = _parse_gvariant_str_list(raw_list)

    managed_ids = {action["id"] for action in SHORTCUT_ACTIONS}
    # Preserve unrelated user custom shortcuts
    updated_list = [cid for cid in custom_list if cid not in managed_ids]

    applied_count = 0
    for action in SHORTCUT_ACTIONS:
        accel = str(shortcuts_cfg.get(action["key"], "") or "").strip()
        cid = action["id"]
        path_schema = f"{CINNAMON_CUSTOM_SCHEMA}:{CINNAMON_CUSTOM_PATH}/{cid}/"
        cmd = action["command"].replace("snipping-tool", executable_prefix, 1)

        if accel:
            updated_list.append(cid)
            _gsettings_set(path_schema, "name", _format_gvariant_str(action["name"]))
            _gsettings_set(path_schema, "command", _format_gvariant_str(cmd))
            _gsettings_set(path_schema, "binding", _format_gvariant_str_list([accel]))
            applied_count += 1
        else:
            # Clear unused managed binding
            subprocess.run(
                ["gsettings", "reset-recursively", path_schema],
                capture_output=True,
                check=False,
            )

    ok = _gsettings_set(
        CINNAMON_SCHEMA,
        "custom-list",
        _format_gvariant_str_list(updated_list),
    )
    if not ok:
        return False, "Failed to update Cinnamon custom-list via gsettings."
    return True, f"Saved and applied {applied_count} global shortcut(s) to Cinnamon."


def format_accel_label(accel: str) -> str:
    """Format GTK accelerator string like '<Super><Shift>s' for display."""
    if not accel:
        return "Not set"
    return (
        accel.replace("<Primary>", "Ctrl+")
        .replace("<Control>", "Ctrl+")
        .replace("<Super>", "Super+")
        .replace("<Shift>", "Shift+")
        .replace("<Alt>", "Alt+")
    )

