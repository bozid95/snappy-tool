"""Screenshot capture, window geometry picking, clipboard, and notification helpers."""

from __future__ import annotations

import datetime
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gtk

from snipping_tool.config import ensure_output_dir

Rect = tuple[int, int, int, int]


def get_screen_size() -> tuple[int, int]:
    """Return full virtual X11 screen (width, height)."""
    screen = Gdk.Screen.get_default()
    return screen.get_width(), screen.get_height()


def clamp_rect_to_screen(rect: Rect) -> Rect:
    """Clamp rectangle coordinates to valid screen bounds."""
    sw, sh = get_screen_size()
    x, y, w, h = rect
    x = max(0, min(x, sw - 2))
    y = max(0, min(y, sh - 2))
    w = max(2, min(w, sw - x))
    h = max(2, min(h, sh - y))
    return (x, y, w, h)


def pick_window_geometry() -> Optional[Rect]:
    """Interactively let the user click an X11 window via xwininfo and return its Rect."""
    if not shutil.which("xwininfo"):
        return None
    res = subprocess.run(
        ["xwininfo", "-frame"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return None

    text = res.stdout
    m_x = re.search(r"Absolute upper-left X:\s+(-?\d+)", text)
    m_y = re.search(r"Absolute upper-left Y:\s+(-?\d+)", text)
    m_w = re.search(r"Width:\s+(\d+)", text)
    m_h = re.search(r"Height:\s+(\d+)", text)
    if not (m_x and m_y and m_w and m_h):
        return None

    rect = (int(m_x.group(1)), int(m_y.group(1)), int(m_w.group(1)), int(m_h.group(1)))
    return clamp_rect_to_screen(rect)


def capture_region_pixbuf(rect: Rect) -> Optional[GdkPixbuf.Pixbuf]:
    """Capture a screen rectangle directly from the X11 root window as a GdkPixbuf."""
    x, y, w, h = clamp_rect_to_screen(rect)
    root = Gdk.get_default_root_window()
    if root is None:
        return None
    return Gdk.pixbuf_get_from_window(root, x, y, w, h)


def build_output_path(output_dir: str, pattern: str, ext: str) -> Path:
    """Build a unique timestamped output file path."""
    folder = ensure_output_dir(output_dir)
    now = datetime.datetime.now()
    try:
        stem = now.strftime(pattern or "Capture_%Y-%m-%d_%H-%M-%S")
    except ValueError:
        stem = now.strftime("Capture_%Y-%m-%d_%H-%M-%S")

    ext_clean = ext.lower().lstrip(".")
    candidate = folder / f"{stem}.{ext_clean}"
    counter = 1
    while candidate.exists():
        candidate = folder / f"{stem}_{counter}.{ext_clean}"
        counter += 1
    return candidate


def save_pixbuf(
    pixbuf: GdkPixbuf.Pixbuf,
    file_path: Path,
    fmt: str = "png",
    quality: int = 95,
) -> Path:
    """Save GdkPixbuf to disk in lossless PNG or high-quality JPEG/WebP format."""
    fmt_low = fmt.lower()
    file_path.parent.mkdir(parents=True, exist_ok=True)
    q = str(max(1, min(100, quality)))

    if fmt_low in ("jpg", "jpeg"):
        pixbuf.savev(str(file_path), "jpeg", ["quality"], [q])
        return file_path

    if fmt_low == "webp":
        try:
            pixbuf.savev(str(file_path), "webp", ["quality"], [q])
            return file_path
        except Exception:
            if shutil.which("ffmpeg"):
                tmp_png = file_path.with_suffix(".tmp.png")
                pixbuf.savev(str(tmp_png), "png", ["compression"], ["3"])
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-i",
                        str(tmp_png),
                        "-c:v",
                        "libwebp",
                        "-quality",
                        q,
                        "-compression_level",
                        "6",
                        str(file_path),
                    ],
                    capture_output=True,
                    check=False,
                )
                tmp_png.unlink(missing_ok=True)
                if file_path.exists():
                    return file_path
            png_path = file_path.with_suffix(".png")
            pixbuf.savev(str(png_path), "png", ["compression"], ["6"])
            return png_path

    # Lossless PNG with balanced compression for sharp text & UI capture
    pixbuf.savev(str(file_path), "png", ["compression"], ["6"])
    return file_path


def copy_pixbuf_to_clipboard(pixbuf: GdkPixbuf.Pixbuf) -> None:
    """Copy a GdkPixbuf directly to the X11 clipboard via GTK."""
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    clipboard.set_image(pixbuf)
    clipboard.store()


def send_notification(title: str, body: str, icon: str = "snipping-tool") -> None:
    """Show a desktop notification via notify-send."""
    if shutil.which("notify-send"):
        subprocess.Popen(
            ["notify-send", "-a", "Snappy Tool", "-i", icon, title, body],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def open_path_in_file_manager(path: Path) -> None:
    """Open file or folder using xdg-open."""
    if shutil.which("xdg-open"):
        subprocess.Popen(
            ["xdg-open", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def list_audio_sources() -> list[tuple[str, str]]:
    """Return list of (device_name, human_label) from PulseAudio/PipeWire via pactl."""
    sources: list[tuple[str, str]] = []
    if not shutil.which("pactl"):
        return sources
    res = subprocess.run(
        ["pactl", "list", "short", "sources"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return sources
    for line in res.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            name = parts[1].strip()
            kind = "System Audio" if name.endswith(".monitor") else "Microphone"
            sources.append((name, f"[{kind}] {name}"))
    return sources


def get_default_system_monitor() -> Optional[str]:
    """Return the PulseAudio/PipeWire monitor source for system audio."""
    if not shutil.which("pactl"):
        return None
    res = subprocess.run(
        ["pactl", "get-default-sink"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0 and res.stdout.strip():
        return f"{res.stdout.strip()}.monitor"
    for name, _label in list_audio_sources():
        if name.endswith(".monitor"):
            return name
    return None
