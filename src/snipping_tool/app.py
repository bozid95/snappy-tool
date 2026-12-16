"""Main GTK3 application for Snipping Tool (Screenshot & Smooth Screen Recorder)."""

from __future__ import annotations

import argparse
import signal
import threading
import time
from pathlib import Path
from typing import Any, Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

try:
    gi.require_version("XApp", "1.0")
    from gi.repository import XApp

    HAS_XAPP = True
except (ImportError, ValueError):
    HAS_XAPP = False

from snipping_tool import __app_name__, __author__, __version__, __website__
from snipping_tool.capture import (
    build_output_path,
    capture_region_pixbuf,
    copy_pixbuf_to_clipboard,
    get_screen_size,
    open_path_in_file_manager,
    pick_window_geometry,
    save_pixbuf,
    send_notification,
)
from snipping_tool.config import ensure_output_dir, load_config, save_config
from snipping_tool.overlay import (
    CountdownOverlay,
    Rect,
    RecordingBorderOverlay,
    RegionSelectorOverlay,
)
from snipping_tool.preview_window import PreviewWindow
from snipping_tool.recorder import ScreenRecorder, signal_running_recorder_to_stop
from snipping_tool.settings_dialog import SettingsDialog
from snipping_tool.shortcuts import (
    apply_cinnamon_shortcuts,
    format_accel_label,
    has_managed_cinnamon_shortcuts,
)

RECORD_COUNTDOWN_SECONDS = 3

APP_CSS = b"""
.micro-heading {
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.7px;
    opacity: 0.58;
}
.small-label {
    font-size: 11px;
}

/* Segmented control track (macOS / GNOME HIG style) */
.segmented-track {
    background-color: alpha(@theme_fg_color, 0.07);
    border-radius: 9px;
    padding: 3px;
}
button.segment-btn {
    background-image: none;
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 6px 14px;
    font-size: 12.5px;
    font-weight: 600;
    box-shadow: none;
    color: @theme_fg_color;
    opacity: 0.78;
}
button.segment-btn label,
button.segment-btn image {
    color: @theme_fg_color;
}
button.segment-btn:hover {
    opacity: 1.0;
    background-color: alpha(@theme_fg_color, 0.04);
}
button.segment-btn:checked {
    opacity: 1.0;
    background-image: none;
    background-color: @theme_base_color;
    border-color: alpha(@theme_fg_color, 0.12);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
    color: #1d6b43;
}
button.segment-btn:checked label,
button.segment-btn:checked image {
    color: #1d6b43;
}
.record-mode button.segment-btn:checked {
    color: #b52b2b;
}
.record-mode button.segment-btn:checked label,
.record-mode button.segment-btn:checked image {
    color: #b52b2b;
}

/* Capture area pills (3-column aligned grid) */
button.target-pill {
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 500;
    border-radius: 8px;
    box-shadow: none;
    background-image: none;
}
button.target-pill:checked {
    background-image: none;
    background-color: #e6f5ed;
    border-color: #2f9e66;
    color: #1d6b43;
    font-weight: 600;
}
button.target-pill:checked label,
button.target-pill:checked image {
    color: #1d6b43;
}
.record-mode button.target-pill:checked {
    background-image: none;
    background-color: #fdeaea;
    border-color: #d94848;
    color: #b52b2b;
}
.record-mode button.target-pill:checked label,
.record-mode button.target-pill:checked image {
    color: #b52b2b;
}

/* Info chip on bottom-left (Screenshot mode) */
button.info-chip {
    background-image: none;
    background-color: alpha(@theme_fg_color, 0.055);
    border: 1px solid alpha(@theme_fg_color, 0.09);
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 11.5px;
    box-shadow: none;
}
button.info-chip:hover {
    background-color: alpha(@theme_fg_color, 0.10);
}

/* Primary & Secondary action buttons */
button.btn-green {
    background-image: none;
    background-color: #2f9e66;
    color: #ffffff;
    border: 1px solid #288958;
    border-radius: 8px;
    padding: 7px 18px;
    font-size: 12.5px;
    font-weight: 600;
    text-shadow: none;
    box-shadow: 0 1px 2px rgba(47, 158, 102, 0.25);
}
button.btn-green label,
button.btn-green image {
    color: #ffffff;
}
button.btn-green:hover {
    background-color: #36b072;
}
button.btn-green:active {
    background-color: #258052;
}

button.btn-red {
    background-image: none;
    background-color: #d94848;
    color: #ffffff;
    border: 1px solid #c23b3b;
    border-radius: 8px;
    padding: 7px 18px;
    font-size: 12.5px;
    font-weight: 600;
    text-shadow: none;
    box-shadow: 0 1px 2px rgba(217, 72, 72, 0.25);
}
button.btn-red label,
button.btn-red image {
    color: #ffffff;
}
button.btn-red:hover {
    background-color: #e35656;
}
button.btn-red:active {
    background-color: #bf3939;
}

button.btn-neutral {
    border-radius: 8px;
    padding: 6px 14px;
    font-size: 12.5px;
}
button.primary-cta {
    min-width: 148px;
    padding: 8px 20px;
}

.settings-card {
    padding: 14px;
    border-radius: 9px;
    background-color: alpha(@theme_fg_color, 0.04);
    border: 1px solid alpha(@theme_fg_color, 0.09);
}
.dialog-footer {
    padding: 12px 16px;
}
.shortcut-empty {
    opacity: 0.65;
}
.preview-canvas {
    background-color: #1e2126;
}
.preview-image {
    box-shadow: 0 4px 18px rgba(0, 0, 0, 0.40);
}
.rec-bar-window {
    background-color: #1c1f24;
    color: #f4f6f8;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 10px;
}
.rec-bar-timer {
    color: #f4f6f8;
    font-family: monospace;
    font-size: 13.5px;
    font-weight: 700;
}
.rec-bar-dim {
    color: rgba(244, 246, 248, 0.60);
    font-size: 10.5px;
}
.rec-bar-window button.flat image {
    color: rgba(244, 246, 248, 0.82);
}
"""


def _install_css() -> None:
    provider = Gtk.CssProvider()
    provider.load_from_data(APP_CSS)
    screen = Gdk.Screen.get_default()
    if screen is not None:
        Gtk.StyleContext.add_provider_for_screen(
            screen,
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )


def find_external_bar_position(
    rect: Rect,
    bar_size: tuple[int, int],
    screen_size: tuple[int, int],
    margin: int = 12,
) -> Optional[tuple[int, int]]:
    """Find a screen position for the floating Stop bar completely outside `rect`.

    Returns (x, y) if the bar fits outside the recorded area with zero overlap,
    or None if the recorded area covers the screen (e.g. Full Screen / maximized window).
    """
    rx, ry, rw, rh = rect
    bw, bh = bar_size
    sw, sh = screen_size
    edge_pad = 6

    # 1. Above the recorded region (aligned to right edge of rect)
    if ry - margin - bh >= edge_pad:
        bx = max(edge_pad, min(rx + rw - bw, sw - bw - edge_pad))
        return (bx, ry - margin - bh)

    # 2. Below the recorded region
    if ry + rh + margin + bh <= sh - edge_pad:
        bx = max(edge_pad, min(rx + rw - bw, sw - bw - edge_pad))
        return (bx, ry + rh + margin)

    # 3. Right of the recorded region
    if rx + rw + margin + bw <= sw - edge_pad:
        by = max(edge_pad, min(ry, sh - bh - edge_pad))
        return (rx + rw + margin, by)

    # 4. Left of the recorded region
    if rx - margin - bw >= edge_pad:
        by = max(edge_pad, min(ry, sh - bh - edge_pad))
        return (rx - margin - bw, by)

    # No room outside the recorded area -> hide floating bar so it won't appear in video
    return None


class RecordingFloatingBar(Gtk.Window):
    """Compact, draggable always-on-top control pill placed outside the recorded region."""

    BAR_ESTIMATED_SIZE = (230, 52)

    def __init__(
        self,
        rect: Rect,
        pos: tuple[int, int],
        stop_shortcut: str,
        on_stop,
        on_cancel=None,
        countdown_mode: bool = False,
    ) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._on_stop = on_stop
        self._on_cancel = on_cancel
        self._is_recording = not countdown_mode
        self._start_ts = time.monotonic()
        self._timer_id = 0
        self.minimized_by_user = False

        self.set_title("● Ready — Snappy Tool" if countdown_mode else "● REC 00:00 — Snappy Tool")
        self.set_decorated(False)
        # Use NORMAL window type so minimizing ALWAYS keeps a visible taskbar entry in Cinnamon
        self.set_type_hint(Gdk.WindowTypeHint.NORMAL)
        self.set_keep_above(True)
        self.stick()
        self.set_skip_taskbar_hint(False)
        self.set_skip_pager_hint(False)
        self.set_resizable(False)
        self.set_icon_name("media-record")
        self.get_style_context().add_class("rec-bar-window")

        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("button-press-event", self._on_drag_start)
        self.connect("window-state-event", self._on_window_state)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(14)
        box.set_margin_end(8)
        self.add(box)

        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        self._label = Gtk.Label()
        self._label.get_style_context().add_class("rec-bar-timer")
        self._label.set_halign(Gtk.Align.START)
        if countdown_mode:
            self._label.set_markup("<span foreground='#ffb74d'>●</span>  Ready")
        else:
            self._label.set_markup("<span foreground='#ff6b6b'>●</span>  00:00")
        info_box.pack_start(self._label, False, False, 0)

        self._dim_lbl = Gtk.Label(label=f"{rect[2]}×{rect[3]} px")
        self._dim_lbl.get_style_context().add_class("rec-bar-dim")
        self._dim_lbl.set_halign(Gtk.Align.START)
        info_box.pack_start(self._dim_lbl, False, False, 0)
        box.pack_start(info_box, False, False, 0)

        self._action_btn = Gtk.Button()
        self._action_btn.get_style_context().add_class("btn-red")
        sbox = Gtk.Box(spacing=6)
        sbox.pack_start(Gtk.Image.new_from_icon_name("media-playback-stop-symbolic", Gtk.IconSize.MENU), False, False, 0)
        self._action_lbl = Gtk.Label(label="Cancel" if countdown_mode else "Stop")
        sbox.pack_start(self._action_lbl, False, False, 0)
        self._action_btn.add(sbox)
        tip = "Stop recording and save video"
        if stop_shortcut:
            tip += f" ({format_accel_label(stop_shortcut)})"
        self._action_btn.set_tooltip_text("Cancel recording" if countdown_mode else tip)
        self._stop_tip = tip
        self._action_btn.connect("clicked", self._on_action_clicked)
        box.pack_start(self._action_btn, False, False, 0)

        min_btn = Gtk.Button.new_from_icon_name("window-minimize-symbolic", Gtk.IconSize.MENU)
        min_btn.set_relief(Gtk.ReliefStyle.NONE)
        min_btn.set_tooltip_text("Hide bar to taskbar (keep out of video)")
        min_btn.connect("clicked", self._on_minimize_clicked)
        box.pack_start(min_btn, False, False, 0)

        self.move(pos[0], pos[1])
        if self._is_recording:
            self._timer_id = GLib.timeout_add(500, self._tick)

    def _on_action_clicked(self, _btn: Gtk.Button) -> None:
        if self._is_recording:
            self._on_stop()
        elif self._on_cancel is not None:
            self._on_cancel()

    def _on_window_state(self, _widget: Gtk.Widget, event: Gdk.EventWindowState) -> bool:
        is_iconified = bool(event.new_window_state & Gdk.WindowState.ICONIFIED)
        if not is_iconified and self.get_visible():
            self.minimized_by_user = False
        return False

    def _on_minimize_clicked(self, _btn: Gtk.Button) -> None:
        self.minimized_by_user = True
        self.iconify()
        send_notification(
            "Snappy Tool — Recording",
            "Control bar hidden. Click Snappy Tool on your dock, the red tray icon, or press Super+Shift+X to stop.",
        )

    def restore_bar(self) -> None:
        """Bring the floating bar back from taskbar/minimized state."""
        self.minimized_by_user = False
        self.deiconify()
        self.show_all()
        self.present()

    def enter_recording_mode(self, rect: Rect) -> None:
        """Transition bar from countdown-ready state into live recording timer state."""
        self._is_recording = True
        self._start_ts = time.monotonic()
        self._dim_lbl.set_text(f"{rect[2]}×{rect[3]} px")
        self._action_lbl.set_text("Stop")
        self._action_btn.set_tooltip_text(self._stop_tip)
        self._label.set_markup("<span foreground='#ff6b6b'>●</span>  00:00")
        self.set_title("● REC 00:00 — Snappy Tool")
        if not self._timer_id:
            self._timer_id = GLib.timeout_add(500, self._tick)

    def _on_drag_start(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1:
            self.begin_move_drag(event.button, int(event.x_root), int(event.y_root), event.time)
            return True
        return False

    def _tick(self) -> bool:
        elapsed = int(time.monotonic() - self._start_ts)
        mins, secs = divmod(elapsed, 60)
        dot_color = "#ff6b6b" if (elapsed % 2 == 0) else "#a83232"
        self._label.set_markup(f"<span foreground='{dot_color}'>●</span>  {mins:02d}:{secs:02d}")
        self.set_title(f"● REC {mins:02d}:{secs:02d} — Snappy Tool")
        return True

    def close_bar(self) -> None:
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0
        self.hide()
        self.destroy()


class MintSnipWindow(Gtk.Window):
    """Compact, HIG-aligned Snipping Tool & Screen Recorder window."""

    def __init__(self, one_shot: bool = False) -> None:
        super().__init__(title=__app_name__)
        self._cfg: dict[str, Any] = load_config()
        self._recorder = ScreenRecorder()
        self._border_overlay: Optional[RecordingBorderOverlay] = None
        self._floating_bar: Optional[RecordingFloatingBar] = None
        self._countdown: Optional[CountdownOverlay] = None
        self._tray_icon = None
        self._tray_timer_id = 0
        self._rec_start_ts = 0.0
        self._one_shot = one_shot
        self._mode = "screenshot"  # screenshot | record
        self._target = "area"      # area | window | full

        self.set_default_size(384, -1)
        self.set_resizable(False)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_icon_name("snipping-tool")
        self.connect("delete-event", self._on_delete_event)

        self._build_ui()
        self._refresh_dynamic_ui()

        # Auto-register default global shortcuts in Cinnamon on first run
        # so Super+Shift+X (Stop Recording) works immediately out of the box.
        if not has_managed_cinnamon_shortcuts():
            apply_cinnamon_shortcuts(self._cfg.get("shortcuts", {}))

        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self._on_sigusr1)

    def _build_ui(self) -> None:
        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.set_title(__app_name__)
        self.set_titlebar(header)

        hdr_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        header.pack_end(hdr_actions)

        btn_folder = Gtk.Button.new_from_icon_name("folder-open-symbolic", Gtk.IconSize.MENU)
        btn_folder.set_relief(Gtk.ReliefStyle.NONE)
        btn_folder.set_tooltip_text("Open output folder")
        btn_folder.connect("clicked", self._open_current_output_folder)
        hdr_actions.pack_start(btn_folder, False, False, 0)

        btn_settings = Gtk.Button.new_from_icon_name("preferences-system-symbolic", Gtk.IconSize.MENU)
        btn_settings.set_relief(Gtk.ReliefStyle.NONE)
        btn_settings.set_tooltip_text("Preferences — Output & Shortcuts")
        btn_settings.connect("clicked", lambda _b: self.open_settings())
        hdr_actions.pack_start(btn_settings, False, False, 0)

        btn_about = Gtk.Button.new_from_icon_name("help-about-symbolic", Gtk.IconSize.MENU)
        btn_about.set_relief(Gtk.ReliefStyle.NONE)
        btn_about.set_tooltip_text("About Snappy Tool & Credits")
        btn_about.connect("clicked", lambda _b: self.open_about())
        hdr_actions.pack_start(btn_about, False, False, 0)

        # Main container following an 8pt spacing system
        self._root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self._root.set_margin_top(14)
        self._root.set_margin_bottom(14)
        self._root.set_margin_start(16)
        self._root.set_margin_end(16)
        self.add(self._root)

        # Section 1: Unified Segmented Mode Control (full aligned width)
        seg_track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        seg_track.set_homogeneous(True)
        seg_track.get_style_context().add_class("segmented-track")
        self._root.pack_start(seg_track, False, False, 0)

        self._rb_ss = self._make_segment_radio(None, "camera-photo-symbolic", "Screenshot")
        self._rb_ss.connect("toggled", self._on_mode_toggled, "screenshot")
        seg_track.pack_start(self._rb_ss, True, True, 0)

        self._rb_rec = self._make_segment_radio(self._rb_ss, "media-record-symbolic", "Screen Record")
        self._rb_rec.connect("toggled", self._on_mode_toggled, "record")
        seg_track.pack_start(self._rb_rec, True, True, 0)

        # Section 2: Capture Area (micro-label + 3 equal aligned pills)
        area_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._root.pack_start(area_section, False, False, 0)

        area_lbl = Gtk.Label(label="CAPTURE AREA")
        area_lbl.set_halign(Gtk.Align.START)
        area_lbl.get_style_context().add_class("micro-heading")
        area_section.pack_start(area_lbl, False, False, 0)

        target_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        target_box.set_homogeneous(True)
        area_section.pack_start(target_box, False, False, 0)

        self._tb_area = self._make_target_pill(None, "edit-select-all-symbolic", "Region")
        self._tb_area.set_tooltip_text("Drag to select a screen region")
        self._tb_area.connect("toggled", self._on_target_toggled, "area")
        target_box.pack_start(self._tb_area, True, True, 0)

        self._tb_window = self._make_target_pill(self._tb_area, "window-maximize-symbolic", "Window")
        self._tb_window.set_tooltip_text("Click any window to capture")
        self._tb_window.connect("toggled", self._on_target_toggled, "window")
        target_box.pack_start(self._tb_window, True, True, 0)

        self._tb_full = self._make_target_pill(self._tb_area, "video-display-symbolic", "Full Screen")
        self._tb_full.set_tooltip_text("Capture the entire display")
        self._tb_full.connect("toggled", self._on_target_toggled, "full")
        target_box.pack_start(self._tb_full, True, True, 0)

        # Subtle visual divider between configuration & primary action
        self._root.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        # Section 3: Balanced Action Bar (Left: context control / info chip | Right: Primary CTA)
        action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self._root.pack_start(action_row, False, False, 0)

        # Left slot: Screenshot info chip (clickable -> Preferences) OR Record audio selector
        self._info_chip = Gtk.Button()
        self._info_chip.get_style_context().add_class("info-chip")
        self._info_chip.set_tooltip_text("Click to customize output format & shortcuts")
        self._info_chip.connect("clicked", lambda _b: self.open_settings())
        chip_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        chip_box.pack_start(Gtk.Image.new_from_icon_name("emblem-system-symbolic", Gtk.IconSize.MENU), False, False, 0)
        self._info_chip_label = Gtk.Label()
        self._info_chip_label.set_ellipsize(3)
        chip_box.pack_start(self._info_chip_label, False, False, 0)
        self._info_chip.add(chip_box)
        action_row.pack_start(self._info_chip, False, False, 0)

        self._audio_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._audio_icon = Gtk.Image.new_from_icon_name("audio-input-microphone-symbolic", Gtk.IconSize.MENU)
        self._audio_box.pack_start(self._audio_icon, False, False, 0)
        self._quick_audio_combo = Gtk.ComboBoxText()
        self._quick_audio_combo.append("none", "Muted")
        self._quick_audio_combo.append("mic", "Microphone")
        self._quick_audio_combo.append("system", "System Audio")
        self._quick_audio_combo.set_tooltip_text("Audio source for screen recording")
        self._quick_audio_combo.set_active_id(self._cfg["recording"].get("audio_mode", "none"))
        self._quick_audio_combo.connect("changed", self._on_quick_audio_changed)
        self._audio_box.pack_start(self._quick_audio_combo, False, False, 0)
        action_row.pack_start(self._audio_box, False, False, 0)

        # Right slot: Proportional Primary CTA
        self._btn_new = Gtk.Button()
        self._btn_new.get_style_context().add_class("primary-cta")
        self._btn_new.get_style_context().add_class("btn-green")
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        btn_box.set_halign(Gtk.Align.CENTER)
        self._btn_new_icon = Gtk.Image.new_from_icon_name("camera-photo-symbolic", Gtk.IconSize.MENU)
        self._btn_new_label = Gtk.Label(label="New Capture")
        btn_box.pack_start(self._btn_new_icon, False, False, 0)
        btn_box.pack_start(self._btn_new_label, False, False, 0)
        self._btn_new.add(btn_box)
        self._btn_new.connect("clicked", lambda _b: self._trigger_from_ui())
        action_row.pack_end(self._btn_new, False, False, 0)

    def _make_segment_radio(self, group: Optional[Gtk.RadioButton], icon_name: str, label: str) -> Gtk.RadioButton:
        rb = Gtk.RadioButton.new_from_widget(group) if group else Gtk.RadioButton()
        rb.set_mode(False)
        rb.get_style_context().add_class("segment-btn")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        box.set_halign(Gtk.Align.CENTER)
        box.pack_start(Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU), False, False, 0)
        box.pack_start(Gtk.Label(label=label), False, False, 0)
        rb.add(box)
        return rb

    def _make_target_pill(self, group: Optional[Gtk.RadioButton], icon_name: str, label: str) -> Gtk.RadioButton:
        rb = Gtk.RadioButton.new_from_widget(group) if group else Gtk.RadioButton()
        rb.set_mode(False)
        rb.get_style_context().add_class("target-pill")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.set_halign(Gtk.Align.CENTER)
        box.pack_start(Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU), False, False, 0)
        box.pack_start(Gtk.Label(label=label), False, False, 0)
        rb.add(box)
        return rb

    def _on_mode_toggled(self, btn: Gtk.RadioButton, mode: str) -> None:
        if btn.get_active():
            self._mode = mode
            self._refresh_dynamic_ui()

    def _on_target_toggled(self, btn: Gtk.RadioButton, target: str) -> None:
        if btn.get_active():
            self._target = target
            self._refresh_dynamic_ui()

    def _on_quick_audio_changed(self, combo: Gtk.ComboBoxText) -> None:
        val = combo.get_active_id()
        if val in ("none", "mic", "system"):
            self._cfg["recording"]["audio_mode"] = val
            save_config(self._cfg)

    def _refresh_dynamic_ui(self) -> None:
        root_ctx = self._root.get_style_context()
        btn_ctx = self._btn_new.get_style_context()
        sc = self._cfg.get("shortcuts", {})

        if self._mode == "record":
            root_ctx.add_class("record-mode")
            btn_ctx.remove_class("btn-green")
            btn_ctx.add_class("btn-red")
            self._btn_new_icon.set_from_icon_name("media-record-symbolic", Gtk.IconSize.MENU)
            self._btn_new_label.set_text("Start Recording")

            self._info_chip.set_no_show_all(True)
            self._info_chip.set_visible(False)
            self._audio_box.set_no_show_all(False)
            self._audio_box.set_visible(True)

            rec = self._cfg["recording"]
            fmt = str(rec.get("format", "mp4")).upper()
            fps = rec.get("fps", 60)
            sc_key = "record_area" if self._target == "area" else "record_window" if self._target == "window" else ""
            hint = format_accel_label(sc.get(sc_key, "")) if sc.get(sc_key) else ""
            tip = f"Record {fmt} at {fps} FPS ({RECORD_COUNTDOWN_SECONDS}s countdown)"
            if hint:
                tip += f" · Shortcut: {hint}"
            self._btn_new.set_tooltip_text(tip)
        else:
            root_ctx.remove_class("record-mode")
            btn_ctx.remove_class("btn-red")
            btn_ctx.add_class("btn-green")
            self._btn_new_icon.set_from_icon_name("camera-photo-symbolic", Gtk.IconSize.MENU)
            self._btn_new_label.set_text("New Capture")

            self._audio_box.set_no_show_all(True)
            self._audio_box.set_visible(False)
            self._info_chip.set_no_show_all(False)
            self._info_chip.set_visible(True)

            ss = self._cfg["screenshot"]
            fmt = str(ss.get("format", "png")).upper()
            chip_parts = [fmt]
            if ss.get("auto_copy_clipboard", True):
                chip_parts.append("Auto-copy")
            else:
                chip_parts.append("Instant")
            self._info_chip_label.set_text(" · ".join(chip_parts))

            sc_map = {"area": "screenshot_area", "window": "screenshot_window", "full": "screenshot_full"}
            sc_key = sc_map.get(self._target, "")
            hint = format_accel_label(sc.get(sc_key, "")) if sc.get(sc_key) else ""
            tip = f"Capture {fmt} immediately"
            if hint:
                tip += f" · Shortcut: {hint}"
            self._btn_new.set_tooltip_text(tip)

    def _open_current_output_folder(self, _btn: Gtk.Button) -> None:
        section = "recording" if self._mode == "record" else "screenshot"
        folder = ensure_output_dir(self._cfg[section]["output_dir"])
        open_path_in_file_manager(folder)

    def open_about(self) -> None:
        about = Gtk.AboutDialog(transient_for=self, modal=True)
        about.set_program_name(__app_name__)
        about.set_version(__version__)
        about.set_logo_icon_name("snipping-tool")
        about.set_comments("Lightweight Screenshot & Smooth 60 FPS Screen Recorder for Linux Mint.")
        about.set_website(__website__)
        about.set_website_label("widodo.my.id")
        about.set_authors([f"{__author__} (https://widodo.my.id)"])
        about.set_copyright(f"© 2026 {__author__}")
        about.set_license_type(Gtk.License.MIT_X11)
        about.run()
        about.destroy()

    def open_settings(self) -> None:
        dialog = SettingsDialog(self, self._cfg, on_saved=self._on_config_saved)
        if dialog.run() == Gtk.ResponseType.OK:
            _new_cfg, msg = dialog.collect_and_save()
            self._refresh_dynamic_ui()
            send_notification(__app_name__, msg)
        dialog.destroy()

    def _on_config_saved(self, new_cfg: dict[str, Any]) -> None:
        self._cfg = new_cfg
        audio_mode = new_cfg["recording"].get("audio_mode", "none")
        if audio_mode in ("none", "mic", "system"):
            self._quick_audio_combo.set_active_id(audio_mode)

    def _trigger_from_ui(self) -> None:
        self.start_action(self._mode, self._target)

    def start_action(self, mode: str, target: str) -> None:
        """Start an instant screenshot or a recording with a 3-2-1 on-screen countdown."""
        if self._recorder.is_recording:
            self.stop_recording()
            return

        self.hide()

        def _launch() -> bool:
            if target == "area":
                label = "Region Screenshot" if mode == "screenshot" else "Region Recording"
                accent = (0.18, 0.62, 0.40) if mode == "screenshot" else (0.85, 0.28, 0.28)
                overlay = RegionSelectorOverlay(
                    on_selected=lambda rect: self._on_rect_ready(mode, rect),
                    mode_label=label,
                    accent_rgb=accent,
                )
                overlay.start()
            elif target == "window":
                self._pick_window_async(mode)
            else:
                sw, sh = get_screen_size()
                self._on_rect_ready(mode, (0, 0, sw, sh))
            return False

        # Brief 180ms settle so main window hides cleanly before capture/selection
        GLib.timeout_add(180, _launch)

    def _pick_window_async(self, mode: str) -> None:
        action_word = "capture" if mode == "screenshot" else "record"
        send_notification(__app_name__, f"Click any window to {action_word} it…")

        def _worker() -> None:
            rect = pick_window_geometry()
            GLib.idle_add(self._on_rect_ready, mode, rect)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_rect_ready(self, mode: str, rect: Optional[Rect]) -> None:
        if rect is None:
            if self._one_shot:
                Gtk.main_quit()
            else:
                self.show_all()
                self._refresh_dynamic_ui()
                self.present()
            return

        if mode == "screenshot":
            self._execute_screenshot(rect)
        else:
            self._start_recording_countdown(rect)

    def _start_recording_countdown(self, rect: Rect) -> None:
        """Show the Stop/Hide bar during the 3-2-1 countdown so it can be hidden before recording starts."""
        sw, sh = get_screen_size()
        bar_w, bar_h = RecordingFloatingBar.BAR_ESTIMATED_SIZE
        bar_pos = find_external_bar_position(rect, (bar_w, bar_h), (sw, sh))
        final_pos = bar_pos if bar_pos is not None else (max(12, (sw - bar_w) // 2), 14)
        stop_sc = self._cfg.get("shortcuts", {}).get("stop_recording", "")

        self._countdown = CountdownOverlay(
            rect=rect,
            seconds=RECORD_COUNTDOWN_SECONDS,
            on_done=lambda completed: self._on_countdown_finished(rect, completed),
            accent_rgb=(0.85, 0.28, 0.28),
        )

        self._floating_bar = RecordingFloatingBar(
            rect=rect,
            pos=final_pos,
            stop_shortcut=stop_sc,
            on_stop=self.stop_recording,
            on_cancel=lambda: self._countdown._finish(completed=False) if self._countdown else None,
            countdown_mode=True,
        )
        self._floating_bar.show_all()
        self._floating_bar.present()

        self._countdown.start()

    def _on_countdown_finished(self, rect: Rect, completed: bool) -> None:
        self._countdown = None
        if not completed:
            if self._floating_bar is not None:
                self._floating_bar.close_bar()
                self._floating_bar = None
            if self._one_shot:
                Gtk.main_quit()
            else:
                self.show_all()
                self._refresh_dynamic_ui()
                self.present()
            return
        self._execute_recording(rect)

    def _execute_screenshot(self, rect: Rect) -> None:
        ss_cfg = self._cfg["screenshot"]
        pixbuf = capture_region_pixbuf(rect)
        if pixbuf is None:
            send_notification(__app_name__, "Failed to capture screenshot.")
            if self._one_shot:
                Gtk.main_quit()
            else:
                self.show_all()
                self._refresh_dynamic_ui()
            return

        saved_path: Optional[Path] = None
        if ss_cfg.get("auto_save", True):
            fmt = ss_cfg.get("format", "png")
            out_path = build_output_path(
                ss_cfg["output_dir"],
                ss_cfg.get("filename_pattern", "Screenshot_%Y-%m-%d_%H-%M-%S"),
                fmt,
            )
            saved_path = save_pixbuf(pixbuf, out_path, fmt, int(ss_cfg.get("quality", 95)))

        if ss_cfg.get("auto_copy_clipboard", True):
            copy_pixbuf_to_clipboard(pixbuf)

        if ss_cfg.get("show_notification", True):
            msg = f"Saved as {saved_path.name}" if saved_path else "Copied to clipboard"
            send_notification("Screenshot Captured", msg)

        if ss_cfg.get("show_preview", True):
            preview = PreviewWindow(
                pixbuf=pixbuf,
                saved_path=saved_path,
                default_fmt=ss_cfg.get("format", "png"),
                default_quality=int(ss_cfg.get("quality", 95)),
                on_new_capture=None if self._one_shot else self._reopen_main,
            )
            if self._one_shot:
                preview.connect("destroy", lambda _w: Gtk.main_quit())
            else:
                preview.connect("destroy", lambda _w: self._reopen_main())
            preview.show_all()
            preview.present()
        else:
            if self._one_shot:
                GLib.timeout_add(300, Gtk.main_quit)
            else:
                self.show_all()
                self._refresh_dynamic_ui()
                self.present()

    def _reopen_main(self) -> None:
        if not self._recorder.is_recording:
            self.show_all()
            self._refresh_dynamic_ui()
            self.present()

    def _execute_recording(self, rect: Rect) -> None:
        rec_cfg = self._cfg["recording"]
        ok, info = self._recorder.start(rect, rec_cfg)
        if not ok:
            if self._floating_bar is not None:
                self._floating_bar.close_bar()
                self._floating_bar = None
            send_notification(f"{__app_name__} — Recording Error", info)
            if self._one_shot:
                Gtk.main_quit()
            else:
                self.show_all()
                self._refresh_dynamic_ui()
            return

        actual_rect = self._recorder.rect or rect
        if rec_cfg.get("show_border", True):
            self._border_overlay = RecordingBorderOverlay(actual_rect)
            self._border_overlay.show_all()

        stop_sc = self._cfg.get("shortcuts", {}).get("stop_recording", "")
        self._rec_start_ts = time.monotonic()
        self._create_tray_icon(stop_sc)

        if self._floating_bar is not None:
            self._floating_bar.enter_recording_mode(actual_rect)
            if not self._floating_bar.minimized_by_user:
                self._floating_bar.present()
        else:
            sw, sh = get_screen_size()
            bar_w, bar_h = RecordingFloatingBar.BAR_ESTIMATED_SIZE
            bar_pos = find_external_bar_position(actual_rect, (bar_w, bar_h), (sw, sh))
            final_pos = bar_pos if bar_pos is not None else (max(12, (sw - bar_w) // 2), 14)
            self._floating_bar = RecordingFloatingBar(
                rect=actual_rect,
                pos=final_pos,
                stop_shortcut=stop_sc,
                on_stop=self.stop_recording,
            )
            self._floating_bar.show_all()
            self._floating_bar.present()

    def _create_tray_icon(self, stop_shortcut: str = "") -> None:
        if not HAS_XAPP:
            return
        try:
            tray = XApp.StatusIcon()
            tray.set_icon_name("media-record")
            tray.set_label("REC 00:00 (Stop)")
            tip = f"{__app_name__} is recording — Click to Stop"
            if stop_shortcut:
                tip += f" ({format_accel_label(stop_shortcut)})"
            tray.set_tooltip_text(tip)
            tray.set_visible(True)

            # Right-click menu fallback
            menu = Gtk.Menu()
            show_item = Gtk.MenuItem(label="Show Floating Stop Bar")
            show_item.connect("activate", lambda *_a: self._restore_floating_bar())
            menu.append(show_item)
            stop_item = Gtk.MenuItem(label="■ Stop Recording")
            stop_item.connect("activate", lambda *_a: self.stop_recording())
            menu.append(stop_item)
            menu.show_all()
            tray.set_secondary_menu(menu)

            # Handle both left-click (button-release-event) and activate signal
            tray.connect("activate", lambda *_args: self.stop_recording())
            tray.connect("button-release-event", self._on_tray_button_release)
            self._tray_icon = tray

            self._tray_timer_id = GLib.timeout_add(500, self._tick_tray_label)
        except Exception:
            self._tray_icon = None

    def _restore_floating_bar(self) -> None:
        if self._floating_bar is not None:
            self._floating_bar.restore_bar()

    def _on_tray_button_release(self, _icon, _x, _y, button: int, _time, _panel_pos) -> None:
        if button == 1:
            self.stop_recording()

    def _tick_tray_label(self) -> bool:
        if self._tray_icon is None or not self._recorder.is_recording:
            return False
        elapsed = int(time.monotonic() - self._rec_start_ts)
        mins, secs = divmod(elapsed, 60)
        try:
            self._tray_icon.set_label(f"REC {mins:02d}:{secs:02d} (Stop)")
        except Exception:
            pass
        return True

    def _destroy_tray_icon(self) -> None:
        if self._tray_timer_id:
            GLib.source_remove(self._tray_timer_id)
            self._tray_timer_id = 0
        if self._tray_icon is not None:
            try:
                self._tray_icon.set_visible(False)
            except Exception:
                pass
            self._tray_icon = None

    def stop_recording(self) -> None:
        if self._border_overlay is not None:
            self._border_overlay.hide()
            self._border_overlay.destroy()
            self._border_overlay = None

        if self._floating_bar is not None:
            self._floating_bar.close_bar()
            self._floating_bar = None

        self._destroy_tray_icon()

        ok, out_path, err = self._recorder.stop()
        if ok and out_path is not None:
            if self._cfg["recording"].get("show_notification", True):
                send_notification("Recording Saved", f"Saved to {out_path}")
        else:
            send_notification(f"{__app_name__} — Recording Failed", err)

        if self._one_shot:
            Gtk.main_quit()
        else:
            self.show_all()
            self._refresh_dynamic_ui()
            self.present()

    def _on_sigusr1(self) -> bool:
        if self._recorder.is_recording:
            self.stop_recording()
        return True

    def _on_delete_event(self, _widget: Gtk.Widget, _event: Gdk.Event) -> bool:
        if self._recorder.is_recording:
            self.stop_recording()
        Gtk.main_quit()
        return False


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="snipping-tool",
        description="Snappy Tool — Screenshot & Smooth Screen Recorder for Linux Mint",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--screenshot-area", action="store_true", help="Capture a selected screen region")
    group.add_argument("--screenshot-window", action="store_true", help="Capture a selected window")
    group.add_argument("--screenshot-full", action="store_true", help="Capture the entire screen")
    group.add_argument("--record-area", action="store_true", help="Record a selected screen region")
    group.add_argument("--record-window", action="store_true", help="Record a selected window")
    group.add_argument("--record-full", action="store_true", help="Record the entire screen")
    group.add_argument("--stop-recording", action="store_true", help="Stop the active screen recording")
    group.add_argument("--settings", action="store_true", help="Open Preferences window")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)

    if args.stop_recording:
        stopped = signal_running_recorder_to_stop()
        if not stopped:
            send_notification(__app_name__, "No active recording found.")
        return 0

    # If a recording is already running and the user launches Snipping Tool again
    # (e.g. from the Start Menu or dock), stop the active recording cleanly.
    if signal_running_recorder_to_stop():
        return 0

    GLib.set_prgname("snipping-tool")
    GLib.set_application_name(__app_name__)
    _install_css()

    direct_actions = {
        "screenshot_area": ("screenshot", "area"),
        "screenshot_window": ("screenshot", "window"),
        "screenshot_full": ("screenshot", "full"),
        "record_area": ("record", "area"),
        "record_window": ("record", "window"),
        "record_full": ("record", "full"),
    }

    chosen_action = None
    for attr, pair in direct_actions.items():
        if getattr(args, attr, False):
            chosen_action = pair
            break

    win = MintSnipWindow(one_shot=chosen_action is not None)

    if args.settings:
        win.show_all()
        win._refresh_dynamic_ui()
        GLib.idle_add(win.open_settings)
    elif chosen_action is not None:
        mode, target = chosen_action
        GLib.idle_add(win.start_action, mode, target)
    else:
        win.show_all()
        win._refresh_dynamic_ui()

    Gtk.main()
    return 0
