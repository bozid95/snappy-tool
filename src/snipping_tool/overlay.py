"""GTK3 fullscreen region selector and click-through recording border overlay."""

from __future__ import annotations

import math
from typing import Callable, Optional

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk


Rect = tuple[int, int, int, int]  # (x, y, width, height)


def _rounded_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


class RegionSelectorOverlay(Gtk.Window):
    """Fullscreen transparent overlay for selecting a rectangular screen region."""

    def __init__(
        self,
        on_selected: Callable[[Optional[Rect]], None],
        mode_label: str = "Select Region",
        accent_rgb: tuple[float, float, float] = (0.35, 0.78, 0.44),
    ) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._on_selected = on_selected
        self._mode_label = mode_label
        self._accent = accent_rgb
        self._start_x = 0
        self._start_y = 0
        self._cur_x = 0
        self._cur_y = 0
        self._dragging = False
        self._finished = False

        screen = Gdk.Screen.get_default()
        self._screen_w = screen.get_width()
        self._screen_h = screen.get_height()

        self.set_title("Snappy Tool - Select Region")
        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_app_paintable(True)
        self.set_accept_focus(True)

        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        self.set_default_size(self._screen_w, self._screen_h)
        self.move(0, 0)
        self.resize(self._screen_w, self._screen_h)

        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.KEY_PRESS_MASK
        )

        self.connect("draw", self._on_draw)
        self.connect("button-press-event", self._on_button_press)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("button-release-event", self._on_button_release)
        self.connect("key-press-event", self._on_key_press)
        self.connect("realize", self._on_realize)

    def _on_realize(self, _widget: Gtk.Widget) -> None:
        gdk_win = self.get_window()
        if gdk_win is not None:
            display = Gdk.Display.get_default()
            cursor = Gdk.Cursor.new_for_display(display, Gdk.CursorType.CROSSHAIR)
            gdk_win.set_cursor(cursor)

    def start(self) -> None:
        self.show_all()
        self.move(0, 0)
        self.resize(self._screen_w, self._screen_h)
        self.present()
        self.grab_focus()

    def _finish(self, rect: Optional[Rect]) -> None:
        if self._finished:
            return
        self._finished = True
        self.hide()
        self.destroy()
        # Delay slightly so the compositor clears the overlay completely before capture
        GLib.timeout_add(160, self._dispatch_callback, rect)

    def _dispatch_callback(self, rect: Optional[Rect]) -> bool:
        self._on_selected(rect)
        return False

    def _current_rect(self) -> Rect:
        x = min(self._start_x, self._cur_x)
        y = min(self._start_y, self._cur_y)
        w = abs(self._cur_x - self._start_x)
        h = abs(self._cur_y - self._start_y)
        return (int(x), int(y), int(w), int(h))

    def _on_button_press(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 3:
            self._finish(None)
            return True
        if event.button == 1:
            self._dragging = True
            self._start_x = int(event.x_root)
            self._start_y = int(event.y_root)
            self._cur_x = self._start_x
            self._cur_y = self._start_y
            self.queue_draw()
        return True

    def _on_motion(self, _widget: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        if self._dragging:
            self._cur_x = int(event.x_root)
            self._cur_y = int(event.y_root)
            self.queue_draw()
        return True

    def _on_button_release(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1 and self._dragging:
            self._dragging = False
            self._cur_x = int(event.x_root)
            self._cur_y = int(event.y_root)
            rect = self._current_rect()
            if rect[2] < 8 or rect[3] < 8:
                self._finish(None)
            else:
                self._finish(rect)
        return True

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self._finish(None)
            return True
        return False

    def _on_draw(self, _widget: Gtk.Widget, cr: cairo.Context) -> bool:
        r, g, b = self._accent

        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0.04, 0.06, 0.09, 0.48)
        cr.paint()

        if self._dragging:
            x, y, w, h = self._current_rect()
            if w > 0 and h > 0:
                # Reveal selected region cleanly
                cr.set_operator(cairo.OPERATOR_CLEAR)
                cr.rectangle(x, y, w, h)
                cr.fill()

                # Crisp selection border
                cr.set_operator(cairo.OPERATOR_OVER)
                cr.set_source_rgba(r, g, b, 0.96)
                cr.set_line_width(2.0)
                cr.rectangle(x + 1, y + 1, max(1, w - 2), max(1, h - 2))
                cr.stroke()

                # Corner accent dots
                for cx, cy in ((x, y), (x + w, y), (x, y + h), (x + w, y + h)):
                    cr.arc(cx, cy, 4.0, 0, 2 * math.pi)
                    cr.set_source_rgba(1.0, 1.0, 1.0, 0.95)
                    cr.fill_preserve()
                    cr.set_source_rgba(r, g, b, 1.0)
                    cr.set_line_width(1.5)
                    cr.stroke()

                # Rounded pill size badge
                badge_text = f"{w} × {h} px"
                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                cr.set_font_size(12.5)
                ext = cr.text_extents(badge_text)
                pad_x, pad_y = 10, 6
                bw = ext.width + pad_x * 2
                bh = ext.height + pad_y * 2
                bx = x
                by = y - bh - 8 if y - bh - 8 >= 6 else y + 8

                _rounded_rect(cr, bx, by, bw, bh, 7)
                cr.set_source_rgba(0.09, 0.11, 0.14, 0.90)
                cr.fill()

                cr.set_source_rgba(1.0, 1.0, 1.0, 0.98)
                cr.move_to(bx + pad_x, by + pad_y + ext.height - 1)
                cr.show_text(badge_text)
        else:
            # Floating top HUD pill
            cr.set_operator(cairo.OPERATOR_OVER)
            hint = f"{self._mode_label}  •  Click and drag to select an area  •  ESC or Right-click to cancel"
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(13.5)
            ext = cr.text_extents(hint)
            pad_x, pad_y = 20, 12
            bw = ext.width + pad_x * 2
            bh = ext.height + pad_y * 2
            bx = (self._screen_w - bw) / 2.0
            by = 28.0

            _rounded_rect(cr, bx, by, bw, bh, bh / 2.0)
            cr.set_source_rgba(0.09, 0.11, 0.14, 0.92)
            cr.fill_preserve()

            cr.set_source_rgba(r, g, b, 0.92)
            cr.set_line_width(1.6)
            cr.stroke()

            cr.set_source_rgba(0.97, 0.98, 0.99, 1.0)
            cr.move_to(bx + pad_x, by + pad_y + ext.height - 1)
            cr.show_text(hint)

        return True


class _BorderStrip(Gtk.Window):
    """Single thin click-through colored strip forming one edge of the recording border."""

    def __init__(self, x: int, y: int, w: int, h: int) -> None:
        super().__init__(type=Gtk.WindowType.POPUP)
        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_app_paintable(True)
        self.set_accept_focus(False)

        screen = Gdk.Screen.get_default()
        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        self.set_default_size(max(1, w), max(1, h))
        self.move(x, y)
        self.resize(max(1, w), max(1, h))

        self.connect("draw", self._on_draw)
        self.connect("realize", self._apply_passthrough)
        self.connect("map-event", self._apply_passthrough)

    def _apply_passthrough(self, *_args) -> bool:
        empty = cairo.Region()
        self.input_shape_combine_region(empty)
        gdk_win = self.get_window()
        if gdk_win is not None:
            gdk_win.input_shape_combine_region(empty, 0, 0)
        return False

    def _on_draw(self, _widget: Gtk.Widget, cr: cairo.Context) -> bool:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0.85, 0.28, 0.28, 0.92)
        cr.paint()
        return True


class RecordingBorderOverlay:
    """4 thin edge strips around the recorded region so the interior is NEVER covered or locked."""

    def __init__(self, rect: Rect) -> None:
        x, y, w, h = rect
        screen = Gdk.Screen.get_default()
        sw, sh = screen.get_width(), screen.get_height()
        t = 3  # Border thickness in pixels

        # Top, Bottom, Left, Right strips placed just outside (or flush at screen edges)
        top_y = max(0, y - t)
        bot_y = min(sh - t, y + h)
        left_x = max(0, x - t)
        right_x = min(sw - t, x + w)
        span_x = max(0, x - t)
        span_w = min(sw - span_x, w + t * 2)

        self._strips: list[_BorderStrip] = [
            _BorderStrip(span_x, top_y, span_w, t),
            _BorderStrip(span_x, bot_y, span_w, t),
            _BorderStrip(left_x, y, t, h),
            _BorderStrip(right_x, y, t, h),
        ]

    def show_all(self) -> None:
        for strip in self._strips:
            strip.show_all()

    def hide(self) -> None:
        for strip in self._strips:
            strip.hide()

    def destroy(self) -> None:
        for strip in self._strips:
            strip.destroy()
        self._strips.clear()


class CountdownOverlay(Gtk.Window):
    """Sleek centered on-screen 3-2-1 countdown badge shown before recording starts."""

    def __init__(
        self,
        rect: Rect,
        seconds: int,
        on_done: Callable[[bool], None],
        accent_rgb: tuple[float, float, float] = (0.85, 0.28, 0.28),
    ) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._total = max(1, seconds)
        self._remaining = self._total
        self._on_done = on_done
        self._accent = accent_rgb
        self._finished = False
        self._timer_id = 0
        self._size = 132

        self.set_title("Snappy Tool - Countdown")
        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_app_paintable(True)
        self.set_accept_focus(True)

        screen = Gdk.Screen.get_default()
        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        self.set_default_size(self._size, self._size)
        self.resize(self._size, self._size)

        # Center inside target rect (clamped to screen bounds)
        rx, ry, rw, rh = rect
        cx = rx + (rw - self._size) // 2
        cy = ry + (rh - self._size) // 2
        cx = max(12, min(cx, screen.get_width() - self._size - 12))
        cy = max(12, min(cy, screen.get_height() - self._size - 12))
        self.move(cx, cy)

        self.add_events(Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("draw", self._on_draw)
        self.connect("key-press-event", self._on_key_press)
        self.connect("button-press-event", self._on_button_press)

    def start(self) -> None:
        self.show_all()
        self.present()
        self._timer_id = GLib.timeout_add(1000, self._tick)

    def _tick(self) -> bool:
        self._remaining -= 1
        if self._remaining <= 0:
            self._finish(completed=True)
            return False
        self.queue_draw()
        return True

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self._finish(completed=False)
            return True
        return False

    def _on_button_press(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 3:
            self._finish(completed=False)
            return True
        return False

    def _finish(self, completed: bool) -> None:
        if self._finished:
            return
        self._finished = True
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0
        self.hide()
        self.destroy()
        # Wait briefly so compositor clears countdown completely before FFmpeg captures frame 1
        GLib.timeout_add(140, self._dispatch, completed)

    def _dispatch(self, completed: bool) -> bool:
        self._on_done(completed)
        return False

    def _on_draw(self, _widget: Gtk.Widget, cr: cairo.Context) -> bool:
        s = self._size
        cx = s / 2.0
        cy = s / 2.0
        radius = s / 2.0 - 8.0
        r, g, b = self._accent

        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.0)
        cr.paint()

        cr.set_operator(cairo.OPERATOR_OVER)

        # Dark translucent circle backdrop
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.set_source_rgba(0.10, 0.12, 0.15, 0.88)
        cr.fill()

        # Subtle background track ring
        cr.arc(cx, cy, radius - 4, 0, 2 * math.pi)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.14)
        cr.set_line_width(4.5)
        cr.stroke()

        # Accent progress ring
        frac = self._remaining / float(self._total)
        start_angle = -math.pi / 2.0
        end_angle = start_angle + (2 * math.pi * frac)
        cr.arc(cx, cy, radius - 4, start_angle, end_angle)
        cr.set_source_rgba(r, g, b, 0.96)
        cr.set_line_width(4.5)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.stroke()

        # Crisp countdown digit
        num_str = str(self._remaining)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(52)
        ext = cr.text_extents(num_str)
        tx = cx - (ext.width / 2.0 + ext.x_bearing)
        ty = cy - (ext.height / 2.0 + ext.y_bearing) - 4
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.98)
        cr.move_to(tx, ty)
        cr.show_text(num_str)

        # Tiny hint below digit
        sub = "ESC cancel"
        cr.set_font_size(10)
        sext = cr.text_extents(sub)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.60)
        cr.move_to(cx - (sext.width / 2.0 + sext.x_bearing), cy + radius - 16)
        cr.show_text(sub)

        return True
