"""Screenshot preview window with responsive fit-to-canvas rendering and quick actions."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gtk

from snipping_tool.capture import (
    copy_pixbuf_to_clipboard,
    get_screen_size,
    open_path_in_file_manager,
    save_pixbuf,
    send_notification,
)


def _format_file_size(path: Optional[Path]) -> str:
    if path is None or not path.exists():
        return ""
    size = path.stat().st_size
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"


class PreviewWindow(Gtk.Window):
    """Displays the full captured screenshot scaled cleanly to fit without cropping."""

    def __init__(
        self,
        pixbuf: GdkPixbuf.Pixbuf,
        saved_path: Optional[Path],
        default_fmt: str = "png",
        default_quality: int = 95,
        on_new_capture=None,
    ) -> None:
        super().__init__(title="Snappy Tool — Screenshot Preview")
        self._pixbuf = pixbuf
        self._saved_path = saved_path
        self._default_fmt = default_fmt
        self._default_quality = default_quality
        self._on_new_capture = on_new_capture

        img_w, img_h = pixbuf.get_width(), pixbuf.get_height()
        sw, sh = get_screen_size()

        # Size the preview window proportionally to the captured image,
        # capped comfortably at 82% of screen dimensions so the full image is visible.
        chrome_w, chrome_h = 48, 128
        max_win_w = int(sw * 0.82)
        max_win_h = int(sh * 0.82)
        target_w = max(520, min(img_w + chrome_w, max_win_w))
        target_h = max(360, min(img_h + chrome_h, max_win_h))

        self.set_default_size(target_w, target_h)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_icon_name("snipping-tool")

        self._header = Gtk.HeaderBar()
        self._header.set_show_close_button(True)
        self._header.set_title("Screenshot Preview")
        self._update_subtitle(zoom_pct=None)
        self.set_titlebar(self._header)

        if on_new_capture is not None:
            btn_new = Gtk.Button()
            btn_new.get_style_context().add_class("btn-neutral")
            box_new = Gtk.Box(spacing=6)
            box_new.pack_start(Gtk.Image.new_from_icon_name("list-add-symbolic", Gtk.IconSize.BUTTON), False, False, 0)
            box_new.pack_start(Gtk.Label(label="New"), False, False, 0)
            btn_new.add(box_new)
            btn_new.set_tooltip_text("Return to Snappy Tool to take another capture")
            btn_new.connect("clicked", self._handle_new)
            self._header.pack_start(btn_new)

        actions_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._header.pack_end(actions_box)

        if saved_path is not None:
            btn_open = Gtk.Button.new_from_icon_name("folder-open-symbolic", Gtk.IconSize.BUTTON)
            btn_open.get_style_context().add_class("btn-neutral")
            btn_open.set_tooltip_text("Show in File Manager")
            btn_open.connect("clicked", self._handle_open_folder)
            actions_box.pack_start(btn_open, False, False, 0)

        btn_copy = Gtk.Button()
        btn_copy.get_style_context().add_class("btn-neutral")
        box_copy = Gtk.Box(spacing=6)
        box_copy.pack_start(Gtk.Image.new_from_icon_name("edit-copy-symbolic", Gtk.IconSize.BUTTON), False, False, 0)
        box_copy.pack_start(Gtk.Label(label="Copy"), False, False, 0)
        btn_copy.add(box_copy)
        btn_copy.set_tooltip_text("Copy screenshot to clipboard")
        btn_copy.connect("clicked", self._handle_copy)
        actions_box.pack_start(btn_copy, False, False, 0)

        btn_save = Gtk.Button()
        btn_save.get_style_context().add_class("btn-green")
        box_save = Gtk.Box(spacing=6)
        box_save.pack_start(Gtk.Image.new_from_icon_name("document-save-as-symbolic", Gtk.IconSize.BUTTON), False, False, 0)
        box_save.pack_start(Gtk.Label(label="Save As…"), False, False, 0)
        btn_save.add(box_save)
        btn_save.set_tooltip_text("Save a copy to another location")
        btn_save.connect("clicked", self._handle_save_as)
        actions_box.pack_start(btn_save, False, False, 0)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(vbox)

        # Responsive fit-to-window Cairo canvas (never crops, preserves aspect ratio)
        self._canvas = Gtk.DrawingArea()
        self._canvas.set_hexpand(True)
        self._canvas.set_vexpand(True)
        self._canvas.connect("draw", self._on_draw_canvas)
        vbox.pack_start(self._canvas, True, True, 0)

        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        vbox.pack_start(sep, False, False, 0)

        status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status_bar.set_margin_top(8)
        status_bar.set_margin_bottom(8)
        status_bar.set_margin_start(14)
        status_bar.set_margin_end(14)
        vbox.pack_end(status_bar, False, False, 0)

        self._status = Gtk.Label()
        self._status.set_halign(Gtk.Align.START)
        self._status.set_ellipsize(3)
        self._status.get_style_context().add_class("dim-label")
        if saved_path:
            self._status.set_text(f"Saved to {saved_path}")
        else:
            self._status.set_text("Not saved to disk yet (Auto-save is off). Click Save As… to keep it.")
        status_bar.pack_start(self._status, True, True, 0)

        self._last_zoom_pct: Optional[int] = None

    def _update_subtitle(self, zoom_pct: Optional[int]) -> None:
        w, h = self._pixbuf.get_width(), self._pixbuf.get_height()
        parts = [f"{w} × {h} px"]
        if zoom_pct is not None:
            parts.append(f"{zoom_pct}%")
        size_str = _format_file_size(self._saved_path)
        if size_str:
            parts.append(size_str)
        if self._saved_path:
            parts.append(self._saved_path.name)
        self._header.set_subtitle("  ·  ".join(parts))

    def _on_draw_canvas(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = widget.get_allocation()
        cw, ch = alloc.width, alloc.height

        # Neutral dark canvas backdrop
        cr.set_source_rgb(0.118, 0.129, 0.149)
        cr.rectangle(0, 0, cw, ch)
        cr.fill()

        img_w = self._pixbuf.get_width()
        img_h = self._pixbuf.get_height()
        if img_w <= 0 or img_h <= 0:
            return True

        pad = 20
        avail_w = max(1, cw - pad * 2)
        avail_h = max(1, ch - pad * 2)

        # Fit entire image inside available canvas; never upscale past 100%
        scale = min(1.0, avail_w / img_w, avail_h / img_h)
        draw_w = img_w * scale
        draw_h = img_h * scale
        dx = (cw - draw_w) / 2.0
        dy = (ch - draw_h) / 2.0

        zoom_pct = max(1, int(round(scale * 100)))
        if zoom_pct != self._last_zoom_pct:
            self._last_zoom_pct = zoom_pct
            self._update_subtitle(zoom_pct)

        # Subtle shadow behind screenshot
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.42)
        cr.rectangle(dx + 3, dy + 4, draw_w, draw_h)
        cr.fill()

        # Draw full screenshot with high-quality filtering
        cr.save()
        cr.translate(dx, dy)
        cr.scale(scale, scale)
        Gdk.cairo_set_source_pixbuf(cr, self._pixbuf, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_BEST)
        cr.rectangle(0, 0, img_w, img_h)
        cr.fill()
        cr.restore()

        # Crisp 1px frame border so light screenshots have clear edges
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
        cr.set_line_width(1.0)
        cr.rectangle(dx - 0.5, dy - 0.5, draw_w + 1.0, draw_h + 1.0)
        cr.stroke()

        return True

    def _handle_new(self, _btn: Gtk.Button) -> None:
        self.close()
        if self._on_new_capture:
            self._on_new_capture()

    def _handle_copy(self, _btn: Gtk.Button) -> None:
        copy_pixbuf_to_clipboard(self._pixbuf)
        self._status.set_text("Copied screenshot to clipboard.")
        send_notification("Snappy Tool", "Screenshot copied to clipboard.")

    def _handle_open_folder(self, _btn: Gtk.Button) -> None:
        if self._saved_path is not None:
            open_path_in_file_manager(self._saved_path.parent)

    def _handle_save_as(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.FileChooserDialog(
            title="Save Screenshot As",
            parent=self,
            action=Gtk.FileChooserAction.SAVE,
        )
        dialog.add_buttons(
            "_Cancel",
            Gtk.ResponseType.CANCEL,
            "_Save",
            Gtk.ResponseType.OK,
        )
        dialog.set_do_overwrite_confirmation(True)
        if self._saved_path is not None:
            dialog.set_current_folder(str(self._saved_path.parent))
            dialog.set_current_name(self._saved_path.name)
        else:
            dialog.set_current_name(f"screenshot.{self._default_fmt}")

        if dialog.run() == Gtk.ResponseType.OK:
            chosen = Path(dialog.get_filename())
            ext = chosen.suffix.lstrip(".").lower() or self._default_fmt
            if not chosen.suffix:
                chosen = chosen.with_suffix(f".{ext}")
            saved = save_pixbuf(self._pixbuf, chosen, ext, self._default_quality)
            self._saved_path = saved
            self._update_subtitle(self._last_zoom_pct)
            self._status.set_text(f"Saved to {saved}")
        dialog.destroy()
