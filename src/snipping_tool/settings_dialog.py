"""Modern Preferences dialog with Screenshot, Recording, and Global Shortcuts pages."""

from __future__ import annotations

import copy
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from snipping_tool.capture import list_audio_sources
from snipping_tool.config import DEFAULT_CONFIG, save_config
from snipping_tool.shortcuts import (
    SHORTCUT_ACTIONS,
    apply_cinnamon_shortcuts,
    format_accel_label,
    is_cinnamon_supported,
)

MODIFIER_KEYVALS = {
    Gdk.KEY_Shift_L,
    Gdk.KEY_Shift_R,
    Gdk.KEY_Control_L,
    Gdk.KEY_Control_R,
    Gdk.KEY_Alt_L,
    Gdk.KEY_Alt_R,
    Gdk.KEY_Super_L,
    Gdk.KEY_Super_R,
    Gdk.KEY_Meta_L,
    Gdk.KEY_Meta_R,
    Gdk.KEY_Caps_Lock,
    Gdk.KEY_Num_Lock,
}

STANDALONE_ALLOWED_KEYS = {
    Gdk.KEY_Print,
    Gdk.KEY_F1,
    Gdk.KEY_F2,
    Gdk.KEY_F3,
    Gdk.KEY_F4,
    Gdk.KEY_F5,
    Gdk.KEY_F6,
    Gdk.KEY_F7,
    Gdk.KEY_F8,
    Gdk.KEY_F9,
    Gdk.KEY_F10,
    Gdk.KEY_F11,
    Gdk.KEY_F12,
}


class ShortcutCaptureButton(Gtk.Button):
    """Interactive button that records a GTK keyboard accelerator on click."""

    def __init__(self, initial_accel: str = "") -> None:
        super().__init__()
        self._accel = initial_accel or ""
        self._capturing = False
        self.set_size_request(185, 32)
        self.get_style_context().add_class("shortcut-btn")
        self._update_label()
        self.connect("clicked", self._on_clicked)
        self.connect("key-press-event", self._on_key_press)
        self.connect("focus-out-event", self._on_focus_out)

    @property
    def accel(self) -> str:
        return self._accel

    def set_accel(self, accel: str) -> None:
        self._accel = accel or ""
        self._capturing = False
        self._update_label()

    def _update_label(self) -> None:
        ctx = self.get_style_context()
        if self._capturing:
            self.set_label("Press keys… (ESC cancel)")
            ctx.add_class("suggested-action")
            ctx.remove_class("shortcut-empty")
        else:
            ctx.remove_class("suggested-action")
            if self._accel:
                self.set_label(format_accel_label(self._accel))
                ctx.remove_class("shortcut-empty")
            else:
                self.set_label("Click to set…")
                ctx.add_class("shortcut-empty")

    def _on_clicked(self, _btn: Gtk.Button) -> None:
        self._capturing = True
        self._update_label()
        self.grab_focus()

    def _on_focus_out(self, _widget: Gtk.Widget, _event: Gdk.EventFocus) -> bool:
        if self._capturing:
            self._capturing = False
            self._update_label()
        return False

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if not self._capturing:
            return False

        keyval = event.keyval
        if keyval == Gdk.KEY_Escape:
            self._capturing = False
            self._update_label()
            return True

        if keyval in MODIFIER_KEYVALS:
            return True

        mod_mask = Gtk.accelerator_get_default_mod_mask()
        mods = Gdk.ModifierType(event.state & mod_mask)

        if not mods and keyval not in STANDALONE_ALLOWED_KEYS:
            return True

        self._accel = Gtk.accelerator_name(keyval, mods)
        self._capturing = False
        self._update_label()
        return True


def _section_heading(title: str) -> Gtk.Label:
    lbl = Gtk.Label()
    lbl.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
    lbl.set_halign(Gtk.Align.START)
    lbl.set_margin_top(6)
    lbl.set_margin_bottom(2)
    return lbl


def _make_card_box() -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    box.get_style_context().add_class("settings-card")
    return box


class SettingsDialog(Gtk.Dialog):
    """Preferences dialog with modern HeaderBar StackSwitcher navigation."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        cfg: dict[str, Any],
        on_saved: Callable[[dict[str, Any]], None],
    ) -> None:
        super().__init__(
            title="Preferences",
            transient_for=parent,
            flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
            use_header_bar=True,
        )
        self._cfg = copy.deepcopy(cfg)
        self._on_saved = on_saved
        self._shortcut_buttons: dict[str, ShortcutCaptureButton] = {}

        self.set_default_size(560, 480)
        self.set_resizable(True)

        # HeaderBar with centered StackSwitcher
        header = self.get_header_bar()
        header.set_show_close_button(True)

        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self._stack.set_transition_duration(180)

        switcher = Gtk.StackSwitcher()
        switcher.set_stack(self._stack)
        header.set_custom_title(switcher)

        self._stack.add_titled(self._wrap_scroll(self._build_screenshot_tab()), "screenshot", "Screenshot")
        self._stack.add_titled(self._wrap_scroll(self._build_recording_tab()), "recording", "Recording")
        self._stack.add_titled(self._wrap_scroll(self._build_shortcuts_tab()), "shortcuts", "Shortcuts")

        content = self.get_content_area()
        content.set_margin_top(0)
        content.set_margin_bottom(0)
        content.set_margin_start(0)
        content.set_margin_end(0)
        content.pack_start(self._stack, True, True, 0)

        # Clean footer action bar with spaced, proportional, colored Save button
        content.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        footer.get_style_context().add_class("dialog-footer")
        content.pack_end(footer, False, False, 0)

        save_btn = Gtk.Button()
        save_btn.get_style_context().add_class("btn-green")
        save_box = Gtk.Box(spacing=6)
        save_box.pack_start(Gtk.Image.new_from_icon_name("document-save-symbolic", Gtk.IconSize.BUTTON), False, False, 0)
        save_box.pack_start(Gtk.Label(label="Save & Apply"), False, False, 0)
        save_btn.add(save_box)
        save_btn.set_tooltip_text("Save settings and apply global Cinnamon shortcuts")
        save_btn.connect("clicked", lambda _b: self.response(Gtk.ResponseType.OK))
        footer.pack_end(save_btn, False, False, 0)

        cancel_btn = Gtk.Button.new_with_label("Cancel")
        cancel_btn.get_style_context().add_class("btn-neutral")
        cancel_btn.set_tooltip_text("Discard changes")
        cancel_btn.connect("clicked", lambda _b: self.response(Gtk.ResponseType.CANCEL))
        footer.pack_end(cancel_btn, False, False, 0)

        self.show_all()

    def _wrap_scroll(self, child: Gtk.Widget) -> Gtk.ScrolledWindow:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(child)
        return scroll

    def _add_grid_row(self, grid: Gtk.Grid, row: int, label_text: str, widget: Gtk.Widget) -> None:
        lbl = Gtk.Label(label=label_text)
        lbl.set_halign(Gtk.Align.START)
        lbl.set_hexpand(False)
        widget.set_hexpand(True)
        grid.attach(lbl, 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)

    def _build_screenshot_tab(self) -> Gtk.Widget:
        ss = self._cfg["screenshot"]
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(16)
        page.set_margin_bottom(16)
        page.set_margin_start(18)
        page.set_margin_end(18)

        page.pack_start(_section_heading("Output & Image Quality"), False, False, 0)
        card1 = _make_card_box()
        grid = Gtk.Grid(column_spacing=14, row_spacing=10)
        card1.pack_start(grid, False, False, 0)

        self._ss_dir = Gtk.FileChooserButton(
            title="Select Screenshot Output Folder",
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        self._ss_dir.set_filename(ss["output_dir"])
        self._add_grid_row(grid, 0, "Output Folder", self._ss_dir)

        self._ss_fmt = Gtk.ComboBoxText()
        self._ss_fmt.append("png", "PNG (Lossless — Sharpest for UI & text)")
        self._ss_fmt.append("jpeg", "JPEG (Smaller file size)")
        self._ss_fmt.append("webp", "WebP (Modern & compact)")
        self._ss_fmt.set_active_id(ss.get("format", "png"))
        self._add_grid_row(grid, 1, "Image Format", self._ss_fmt)

        self._ss_quality = Gtk.SpinButton.new_with_range(10, 100, 1)
        self._ss_quality.set_value(int(ss.get("quality", 95)))
        self._ss_quality.set_tooltip_text("Applies to JPEG and WebP formats (PNG is always lossless)")
        self._add_grid_row(grid, 2, "JPEG / WebP Quality", self._ss_quality)

        self._ss_pattern = Gtk.Entry()
        self._ss_pattern.set_text(ss.get("filename_pattern", "Screenshot_%Y-%m-%d_%H-%M-%S"))
        self._ss_pattern.set_tooltip_text("Uses strftime placeholders, e.g. Screenshot_%Y-%m-%d_%H-%M-%S")
        self._add_grid_row(grid, 3, "Filename Pattern", self._ss_pattern)

        page.pack_start(card1, False, False, 0)

        page.pack_start(_section_heading("After Capture Behavior"), False, False, 0)
        card2 = _make_card_box()

        self._ss_autosave = Gtk.CheckButton.new_with_label("Automatically save screenshots to output folder")
        self._ss_autosave.set_active(bool(ss.get("auto_save", True)))
        card2.pack_start(self._ss_autosave, False, False, 0)

        self._ss_autocopy = Gtk.CheckButton.new_with_label("Automatically copy screenshot to clipboard")
        self._ss_autocopy.set_active(bool(ss.get("auto_copy_clipboard", True)))
        card2.pack_start(self._ss_autocopy, False, False, 0)

        self._ss_preview = Gtk.CheckButton.new_with_label("Open preview window after capturing")
        self._ss_preview.set_active(bool(ss.get("show_preview", True)))
        card2.pack_start(self._ss_preview, False, False, 0)

        self._ss_notify = Gtk.CheckButton.new_with_label("Show desktop notification")
        self._ss_notify.set_active(bool(ss.get("show_notification", True)))
        card2.pack_start(self._ss_notify, False, False, 0)

        page.pack_start(card2, False, False, 0)
        return page

    def _build_recording_tab(self) -> Gtk.Widget:
        rec = self._cfg["recording"]
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(16)
        page.set_margin_bottom(16)
        page.set_margin_start(18)
        page.set_margin_end(18)

        page.pack_start(_section_heading("Video Output & Quality"), False, False, 0)
        card1 = _make_card_box()
        grid = Gtk.Grid(column_spacing=14, row_spacing=10)
        card1.pack_start(grid, False, False, 0)

        self._rec_dir = Gtk.FileChooserButton(
            title="Select Recording Output Folder",
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        self._rec_dir.set_filename(rec["output_dir"])
        self._add_grid_row(grid, 0, "Output Folder", self._rec_dir)

        self._rec_fmt = Gtk.ComboBoxText()
        self._rec_fmt.append("mp4", "MP4 — H.264 (Best compatibility)")
        self._rec_fmt.append("mkv", "MKV — H.264 (Resilient container)")
        self._rec_fmt.append("webm", "WebM — VP9 (Web-friendly)")
        self._rec_fmt.append("gif", "GIF — Smooth 2-pass palette (No audio)")
        self._rec_fmt.set_active_id(rec.get("format", "mp4"))
        self._add_grid_row(grid, 1, "Video Format", self._rec_fmt)

        self._rec_fps = Gtk.ComboBoxText()
        self._rec_fps.append("60", "60 FPS (Ultra Smooth)")
        self._rec_fps.append("30", "30 FPS (Standard)")
        self._rec_fps.append("24", "24 FPS (Cinematic)")
        self._rec_fps.append("15", "15 FPS (Lightweight)")
        self._rec_fps.set_active_id(str(rec.get("fps", 60)))
        self._add_grid_row(grid, 2, "Frame Rate", self._rec_fps)

        self._rec_quality = Gtk.ComboBoxText()
        self._rec_quality.append("high", "High — Crisp & sharp (CRF 16)")
        self._rec_quality.append("medium", "Balanced (CRF 20)")
        self._rec_quality.append("fast", "Lightweight — Low CPU (CRF 24)")
        self._rec_quality.set_active_id(rec.get("quality", "high"))
        self._add_grid_row(grid, 3, "Encoding Quality", self._rec_quality)

        self._rec_pattern = Gtk.Entry()
        self._rec_pattern.set_text(rec.get("filename_pattern", "Recording_%Y-%m-%d_%H-%M-%S"))
        self._add_grid_row(grid, 4, "Filename Pattern", self._rec_pattern)

        page.pack_start(card1, False, False, 0)

        page.pack_start(_section_heading("Audio & Visual Options"), False, False, 0)
        card2 = _make_card_box()
        grid2 = Gtk.Grid(column_spacing=14, row_spacing=10)
        card2.pack_start(grid2, False, False, 0)

        self._rec_audio = Gtk.ComboBoxText()
        self._rec_audio.append("none", "No Audio (Muted)")
        self._rec_audio.append("mic", "Microphone (Default Input)")
        self._rec_audio.append("system", "System Audio (Desktop Sound)")
        self._rec_audio.append("custom", "Specific Audio Device…")
        self._rec_audio.set_active_id(rec.get("audio_mode", "none"))
        self._rec_audio.connect("changed", self._on_audio_mode_changed)
        self._add_grid_row(grid2, 0, "Audio Source", self._rec_audio)

        self._rec_audio_dev = Gtk.ComboBoxText()
        sources = list_audio_sources()
        if not sources:
            self._rec_audio_dev.append("default", "default")
        else:
            for dev_id, label in sources:
                self._rec_audio_dev.append(dev_id, label)
        saved_dev = rec.get("audio_device", "default")
        if not self._rec_audio_dev.set_active_id(saved_dev):
            self._rec_audio_dev.set_active(0)
        self._rec_audio_dev.set_sensitive(rec.get("audio_mode") == "custom")
        self._add_grid_row(grid2, 1, "Audio Device", self._rec_audio_dev)

        self._rec_cursor = Gtk.CheckButton.new_with_label("Capture mouse cursor in video")
        self._rec_cursor.set_active(bool(rec.get("draw_mouse", True)))
        card2.pack_start(self._rec_cursor, False, False, 0)

        self._rec_border = Gtk.CheckButton.new_with_label("Show red border outline around recorded area")
        self._rec_border.set_active(bool(rec.get("show_border", True)))
        card2.pack_start(self._rec_border, False, False, 0)

        self._rec_notify = Gtk.CheckButton.new_with_label("Show desktop notification when recording finishes")
        self._rec_notify.set_active(bool(rec.get("show_notification", True)))
        card2.pack_start(self._rec_notify, False, False, 0)

        page.pack_start(card2, False, False, 0)
        return page

    def _on_audio_mode_changed(self, combo: Gtk.ComboBoxText) -> None:
        self._rec_audio_dev.set_sensitive(combo.get_active_id() == "custom")

    def _build_shortcuts_tab(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(16)
        page.set_margin_bottom(16)
        page.set_margin_start(18)
        page.set_margin_end(18)

        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header_row.pack_start(_section_heading("Global Keyboard Shortcuts"), True, True, 0)

        reset_btn = Gtk.Button.new_with_label("Reset Defaults")
        reset_btn.set_tooltip_text("Restore recommended default shortcuts")
        reset_btn.connect("clicked", self._reset_default_shortcuts)
        header_row.pack_end(reset_btn, False, False, 0)
        page.pack_start(header_row, False, False, 0)

        info_text = (
            "Click any shortcut button, then press your desired key combination (e.g. Super+Shift+S). "
            "Shortcuts are automatically registered in Linux Mint Cinnamon when you click Save & Apply."
            if is_cinnamon_supported()
            else "Click any shortcut button, then press your desired key combination. "
            "(Automatic global registration requires Cinnamon desktop.)"
        )
        info = Gtk.Label(label=info_text)
        info.set_halign(Gtk.Align.START)
        info.set_line_wrap(True)
        info.set_xalign(0.0)
        info.get_style_context().add_class("dim-label")
        page.pack_start(info, False, False, 0)

        card = _make_card_box()
        shortcuts_cfg = self._cfg.get("shortcuts", {})

        for idx, action in enumerate(SHORTCUT_ACTIONS):
            if idx > 0:
                card.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            title_lbl = Gtk.Label()
            title_lbl.set_markup(f"<b>{action['name'].replace('Snappy Tool - ', '')}</b>")
            title_lbl.set_halign(Gtk.Align.START)
            desc_lbl = Gtk.Label(label=action.get("desc", ""))
            desc_lbl.set_halign(Gtk.Align.START)
            desc_lbl.get_style_context().add_class("dim-label")
            desc_lbl.get_style_context().add_class("small-label")
            text_box.pack_start(title_lbl, False, False, 0)
            text_box.pack_start(desc_lbl, False, False, 0)
            row_box.pack_start(text_box, True, True, 0)

            cap_btn = ShortcutCaptureButton(shortcuts_cfg.get(action["key"], ""))
            self._shortcut_buttons[action["key"]] = cap_btn
            row_box.pack_start(cap_btn, False, False, 0)

            clear_btn = Gtk.Button.new_from_icon_name("edit-clear-symbolic", Gtk.IconSize.BUTTON)
            clear_btn.set_tooltip_text("Clear this shortcut")
            clear_btn.connect("clicked", lambda _b, btn=cap_btn: btn.set_accel(""))
            row_box.pack_start(clear_btn, False, False, 0)

            card.pack_start(row_box, False, False, 0)

        page.pack_start(card, False, False, 0)
        return page

    def _reset_default_shortcuts(self, _btn: Gtk.Button) -> None:
        defaults = DEFAULT_CONFIG["shortcuts"]
        for key, btn in self._shortcut_buttons.items():
            btn.set_accel(defaults.get(key, ""))

    def collect_and_save(self) -> tuple[dict[str, Any], str]:
        """Read all widgets, persist config.json, and apply Cinnamon shortcuts."""
        ss = self._cfg["screenshot"]
        ss["output_dir"] = self._ss_dir.get_filename() or ss["output_dir"]
        ss["format"] = self._ss_fmt.get_active_id() or "png"
        ss["quality"] = int(self._ss_quality.get_value())
        ss["filename_pattern"] = self._ss_pattern.get_text().strip() or "Screenshot_%Y-%m-%d_%H-%M-%S"
        ss["auto_save"] = self._ss_autosave.get_active()
        ss["auto_copy_clipboard"] = self._ss_autocopy.get_active()
        ss["show_preview"] = self._ss_preview.get_active()
        ss["show_notification"] = self._ss_notify.get_active()

        rec = self._cfg["recording"]
        rec["output_dir"] = self._rec_dir.get_filename() or rec["output_dir"]
        rec["format"] = self._rec_fmt.get_active_id() or "mp4"
        rec["fps"] = int(self._rec_fps.get_active_id() or "60")
        rec["quality"] = self._rec_quality.get_active_id() or "high"
        rec["audio_mode"] = self._rec_audio.get_active_id() or "none"
        rec["audio_device"] = self._rec_audio_dev.get_active_id() or "default"
        rec["filename_pattern"] = self._rec_pattern.get_text().strip() or "Recording_%Y-%m-%d_%H-%M-%S"
        rec["draw_mouse"] = self._rec_cursor.get_active()
        rec["show_border"] = self._rec_border.get_active()
        rec["show_notification"] = self._rec_notify.get_active()

        sc = self._cfg["shortcuts"]
        for key, btn in self._shortcut_buttons.items():
            sc[key] = btn.accel

        save_config(self._cfg)
        _ok, msg = apply_cinnamon_shortcuts(sc)
        self._on_saved(self._cfg)
        return self._cfg, msg
