"""Comprehensive unit & edge-case tests for Snipping Tool."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf

from snipping_tool import app as app_mod
from snipping_tool import capture as capture_mod
from snipping_tool import config as config_mod
from snipping_tool import recorder as recorder_mod
from snipping_tool import shortcuts as shortcuts_mod


class TestConfig(unittest.TestCase):
    def test_default_delays_and_quality(self) -> None:
        self.assertEqual(config_mod.DEFAULT_CONFIG["screenshot"]["delay_seconds"], 0)
        self.assertEqual(config_mod.DEFAULT_CONFIG["recording"]["delay_seconds"], 3)
        self.assertEqual(config_mod.DEFAULT_CONFIG["screenshot"]["format"], "png")
        self.assertEqual(config_mod.DEFAULT_CONFIG["screenshot"]["quality"], 95)
        self.assertEqual(config_mod.DEFAULT_CONFIG["recording"]["format"], "mp4")
        self.assertEqual(config_mod.DEFAULT_CONFIG["recording"]["fps"], 60)
        self.assertEqual(config_mod.DEFAULT_CONFIG["recording"]["quality"], "high")

    def test_deep_merge_preserves_defaults_and_extra_keys(self) -> None:
        merged = config_mod._deep_merge(
            config_mod.DEFAULT_CONFIG,
            {"recording": {"fps": 30}, "custom_extra": "keep"},
        )
        self.assertEqual(merged["recording"]["fps"], 30)
        self.assertEqual(merged["recording"]["format"], "mp4")
        self.assertEqual(merged["screenshot"]["format"], "png")
        self.assertEqual(merged["custom_extra"], "keep")

    def test_save_load_roundtrip_and_corrupt_json_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "cfg"
            cfg_file = cfg_dir / "config.json"
            with (
                mock.patch.object(config_mod, "CONFIG_DIR", cfg_dir),
                mock.patch.object(config_mod, "CONFIG_FILE", cfg_file),
            ):
                # Missing file -> defaults
                loaded = config_mod.load_config()
                self.assertEqual(loaded["recording"]["fps"], 60)

                # Save & reload
                loaded["recording"]["fps"] = 24
                config_mod.save_config(loaded)
                self.assertTrue(cfg_file.exists())
                reloaded = config_mod.load_config()
                self.assertEqual(reloaded["recording"]["fps"], 24)

                # Corrupt JSON -> safe fallback to defaults
                cfg_file.write_text("{not valid json!!!", encoding="utf-8")
                fallback = config_mod.load_config()
                self.assertEqual(fallback["recording"]["fps"], 60)

                # Non-dict JSON -> safe fallback
                cfg_file.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
                fallback2 = config_mod.load_config()
                self.assertEqual(fallback2["screenshot"]["format"], "png")

    def test_ensure_output_dir_creates_nested(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            nested = Path(tmp) / "a" / "b" / "c"
            result = config_mod.ensure_output_dir(str(nested))
            self.assertTrue(result.exists() and result.is_dir())


class TestCaptureAndGeometry(unittest.TestCase):
    def test_clamp_rect_edge_cases(self) -> None:
        with mock.patch.object(capture_mod, "get_screen_size", return_value=(1920, 1080)):
            # Negative coordinates (partially off top-left)
            self.assertEqual(capture_mod.clamp_rect_to_screen((-30, -15, 400, 300)), (0, 0, 400, 300))
            # Overflowing bottom-right
            self.assertEqual(capture_mod.clamp_rect_to_screen((1700, 900, 500, 400)), (1700, 900, 220, 180))
            # Way out of bounds
            self.assertEqual(capture_mod.clamp_rect_to_screen((5000, 5000, 100, 100)), (1918, 1078, 2, 2))
            # Tiny / zero dimensions
            self.assertEqual(capture_mod.clamp_rect_to_screen((100, 100, 0, 1)), (100, 100, 2, 2))
            # Exact full screen
            self.assertEqual(capture_mod.clamp_rect_to_screen((0, 0, 1920, 1080)), (0, 0, 1920, 1080))

    def test_build_output_path_collisions_and_bad_pattern(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p1 = capture_mod.build_output_path(tmp, "FixedName", ".PNG")
            self.assertEqual(p1.name, "FixedName.png")
            p1.write_bytes(b"x")

            p2 = capture_mod.build_output_path(tmp, "FixedName", "png")
            self.assertEqual(p2.name, "FixedName_1.png")
            p2.write_bytes(b"x")

            p3 = capture_mod.build_output_path(tmp, "FixedName", "png")
            self.assertEqual(p3.name, "FixedName_2.png")

            # Empty pattern falls back gracefully
            p_empty = capture_mod.build_output_path(tmp, "", "mp4")
            self.assertTrue(p_empty.name.startswith("Capture_"))
            self.assertTrue(p_empty.name.endswith(".mp4"))

    def test_save_pixbuf_png_jpeg_webp(self) -> None:
        pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 64, 48)
        pb.fill(0x2F9E66FF)

        with tempfile.TemporaryDirectory() as tmp:
            # PNG lossless
            png_out = capture_mod.save_pixbuf(pb, Path(tmp) / "shot.png", "png", 95)
            self.assertTrue(png_out.exists())
            self.assertTrue(png_out.read_bytes().startswith(b"\x89PNG"))

            # JPEG
            jpg_out = capture_mod.save_pixbuf(pb, Path(tmp) / "shot.jpeg", "jpeg", 95)
            self.assertTrue(jpg_out.exists())
            self.assertTrue(jpg_out.read_bytes().startswith(b"\xff\xd8"))

            # WebP (native or ffmpeg fallback)
            webp_out = capture_mod.save_pixbuf(pb, Path(tmp) / "shot.webp", "webp", 95)
            self.assertTrue(webp_out.exists())
            self.assertGreater(webp_out.stat().st_size, 0)

    def test_pick_window_geometry_parsing_and_failures(self) -> None:
        sample_ok = """
          Absolute upper-left X:  120
          Absolute upper-left Y:  84
          Width: 960
          Height: 600
        """
        with (
            mock.patch("shutil.which", return_value="/usr/bin/xwininfo"),
            mock.patch.object(capture_mod, "get_screen_size", return_value=(1920, 1080)),
            mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stdout=sample_ok)),
        ):
            self.assertEqual(capture_mod.pick_window_geometry(), (120, 84, 960, 600))

        # Negative coordinates clamped cleanly
        sample_neg = """
          Absolute upper-left X:  -10
          Absolute upper-left Y:  -5
          Width: 1930
          Height: 1090
        """
        with (
            mock.patch("shutil.which", return_value="/usr/bin/xwininfo"),
            mock.patch.object(capture_mod, "get_screen_size", return_value=(1920, 1080)),
            mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stdout=sample_neg)),
        ):
            self.assertEqual(capture_mod.pick_window_geometry(), (0, 0, 1920, 1080))

        # Cancelled / non-zero returncode
        with (
            mock.patch("shutil.which", return_value="/usr/bin/xwininfo"),
            mock.patch("subprocess.run", return_value=mock.Mock(returncode=1, stdout="")),
        ):
            self.assertIsNone(capture_mod.pick_window_geometry())

        # Missing xwininfo
        with mock.patch("shutil.which", return_value=None):
            self.assertIsNone(capture_mod.pick_window_geometry())

    def test_audio_sources_and_monitor(self) -> None:
        pactl_out = (
            "0\talsa_output.pci.analog-stereo.monitor\tPipeWire\ts16le 2ch 48000Hz\tRUNNING\n"
            "1\talsa_input.pci.analog-stereo\tPipeWire\ts16le 2ch 48000Hz\tIDLE\n"
        )
        with (
            mock.patch("shutil.which", return_value="/usr/bin/pactl"),
            mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stdout=pactl_out)),
        ):
            sources = capture_mod.list_audio_sources()
            self.assertEqual(len(sources), 2)
            self.assertIn("[System Audio]", sources[0][1])
            self.assertIn("[Microphone]", sources[1][1])

        with (
            mock.patch("shutil.which", return_value="/usr/bin/pactl"),
            mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stdout="alsa_output.default\n")),
        ):
            self.assertEqual(capture_mod.get_default_system_monitor(), "alsa_output.default.monitor")


class TestShortcuts(unittest.TestCase):
    def test_parse_and_format_gvariant_list(self) -> None:
        self.assertEqual(shortcuts_mod._parse_gvariant_str_list("@as []"), [])
        self.assertEqual(shortcuts_mod._parse_gvariant_str_list(""), [])
        self.assertEqual(shortcuts_mod._parse_gvariant_str_list("malformed"), [])
        self.assertEqual(
            shortcuts_mod._parse_gvariant_str_list("['custom0', 'snipping-tool-ss-area']"),
            ["custom0", "snipping-tool-ss-area"],
        )
        self.assertEqual(shortcuts_mod._format_gvariant_str_list([]), "@as []")
        self.assertEqual(shortcuts_mod._format_gvariant_str_list(["a", "b"]), "['a', 'b']")

    def test_format_accel_label(self) -> None:
        self.assertEqual(shortcuts_mod.format_accel_label("<Super><Shift>s"), "Super+Shift+s")
        self.assertEqual(shortcuts_mod.format_accel_label("<Primary><Alt>r"), "Ctrl+Alt+r")
        self.assertEqual(shortcuts_mod.format_accel_label("<Control>Print"), "Ctrl+Print")
        self.assertEqual(shortcuts_mod.format_accel_label(""), "Not set")

    def test_apply_cinnamon_shortcuts_preserves_unrelated_entries(self) -> None:
        calls: list[list[str]] = []

        def fake_run(cmd, **_kwargs):
            calls.append(cmd)
            if cmd[:3] == ["gsettings", "get", shortcuts_mod.CINNAMON_SCHEMA]:
                return mock.Mock(returncode=0, stdout="['custom0', 'snipping-tool-open']")
            return mock.Mock(returncode=0, stdout="")

        with (
            mock.patch.object(shortcuts_mod, "is_cinnamon_supported", return_value=True),
            mock.patch("subprocess.run", side_effect=fake_run),
        ):
            ok, msg = shortcuts_mod.apply_cinnamon_shortcuts(
                {
                    "open_app": "",
                    "screenshot_area": "<Super><Shift>s",
                    "stop_recording": "<Super><Shift>x",
                }
            )
            self.assertTrue(ok)
            self.assertIn("2 global shortcut(s)", msg)
            custom_list_sets = [
                c for c in calls
                if len(c) >= 5 and c[1] == "set" and c[2] == shortcuts_mod.CINNAMON_SCHEMA and c[3] == "custom-list"
            ]
            self.assertEqual(len(custom_list_sets), 1)
            written = custom_list_sets[0][4]
            self.assertIn("custom0", written)
            self.assertIn("snipping-tool-ss-area", written)
            self.assertIn("snipping-tool-stop-rec", written)
            self.assertNotIn("snipping-tool-open", written)

    def test_apply_cinnamon_shortcuts_non_cinnamon(self) -> None:
        with mock.patch.object(shortcuts_mod, "is_cinnamon_supported", return_value=False):
            ok, msg = shortcuts_mod.apply_cinnamon_shortcuts({})
            self.assertFalse(ok)
            self.assertIn("Cinnamon", msg)


class TestRecorderUnitAndLiveFFmpeg(unittest.TestCase):
    def test_odd_dimensions_rounded_even_and_double_start_blocked(self) -> None:
        rec = recorder_mod.ScreenRecorder()
        fake_proc = mock.Mock()
        fake_proc.poll.return_value = None

        with tempfile.TemporaryDirectory() as tmp:
            cfg = dict(config_mod.DEFAULT_CONFIG["recording"])
            cfg["output_dir"] = tmp

            with (
                mock.patch("shutil.which", return_value="/usr/bin/ffmpeg"),
                mock.patch.object(recorder_mod, "clamp_rect_to_screen", return_value=(11, 13, 333, 211)),
                mock.patch("subprocess.Popen", return_value=fake_proc) as popen_mock,
            ):
                ok, _info = rec.start((11, 13, 333, 211), cfg)
                self.assertTrue(ok)
                self.assertEqual(rec.rect, (11, 13, 332, 210))

                cmd = popen_mock.call_args[0][0]
                self.assertIn("332x210", cmd)
                self.assertIn("-fps_mode", cmd)
                self.assertIn("cfr", cmd)
                self.assertIn("libx264", cmd)

                # Second start while active must fail cleanly
                ok2, msg2 = rec.start((0, 0, 100, 100), cfg)
                self.assertFalse(ok2)
                self.assertIn("already", msg2)

    def test_stop_without_start_and_missing_ffmpeg(self) -> None:
        rec = recorder_mod.ScreenRecorder()
        ok, path, msg = rec.stop()
        self.assertFalse(ok)
        self.assertIsNone(path)
        self.assertTrue(bool(msg))

        with mock.patch("shutil.which", return_value=None):
            ok_s, msg_s = rec.start((0, 0, 100, 100), config_mod.DEFAULT_CONFIG["recording"])
            self.assertFalse(ok_s)
            self.assertIn("FFmpeg", msg_s)

    def test_signal_running_recorder_delivers_sigusr1(self) -> None:
        import os
        import signal

        received = []
        old_handler = signal.getsignal(signal.SIGUSR1)

        def _handler(_signum, _frame):
            received.append(True)

        signal.signal(signal.SIGUSR1, _handler)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                pid_file = Path(tmp) / "rec.pid"
                pid_file.write_text(str(os.getpid()), encoding="utf-8")
                with mock.patch.object(recorder_mod, "PID_FILE", pid_file):
                    ok = recorder_mod.signal_running_recorder_to_stop()
                    self.assertTrue(ok)
                    self.assertEqual(received, [True])
        finally:
            signal.signal(signal.SIGUSR1, old_handler)

    def test_signal_running_recorder_stale_and_missing_pid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "rec.pid"
            with mock.patch.object(recorder_mod, "PID_FILE", pid_file):
                # Missing PID file
                self.assertFalse(recorder_mod.signal_running_recorder_to_stop())

                # Corrupt PID file
                pid_file.write_text("not-a-pid", encoding="utf-8")
                self.assertFalse(recorder_mod.signal_running_recorder_to_stop())
                self.assertFalse(pid_file.exists())

                # Non-existent PID
                pid_file.write_text("9999999", encoding="utf-8")
                self.assertFalse(recorder_mod.signal_running_recorder_to_stop())
                self.assertFalse(pid_file.exists())

    def test_invalid_format_falls_back_to_mp4(self) -> None:
        rec = recorder_mod.ScreenRecorder()
        fake_proc = mock.Mock()
        fake_proc.poll.return_value = None
        with tempfile.TemporaryDirectory() as tmp:
            cfg = dict(config_mod.DEFAULT_CONFIG["recording"])
            cfg["output_dir"] = tmp
            cfg["format"] = "avi_unsupported"
            with (
                mock.patch("shutil.which", return_value="/usr/bin/ffmpeg"),
                mock.patch.object(recorder_mod, "clamp_rect_to_screen", return_value=(0, 0, 640, 480)),
                mock.patch("subprocess.Popen", return_value=fake_proc),
            ):
                ok, out = rec.start((0, 0, 640, 480), cfg)
                self.assertTrue(ok)
                self.assertTrue(out.endswith(".mp4"))

    def test_border_overlay_uses_four_thin_strips_never_locking_interior(self) -> None:
        from snipping_tool import overlay as overlay_mod

        fake_screen = mock.Mock()
        fake_screen.get_width.return_value = 1920
        fake_screen.get_height.return_value = 1080
        created: list[tuple[int, int, int, int]] = []

        def fake_strip(x: int, y: int, w: int, h: int):
            created.append((x, y, w, h))
            return mock.Mock()

        with (
            mock.patch.object(overlay_mod.Gdk.Screen, "get_default", return_value=fake_screen),
            mock.patch.object(overlay_mod, "_BorderStrip", side_effect=fake_strip),
        ):
            # Test Region, Window at origin, and Full Screen
            for rect in ((200, 150, 800, 600), (0, 0, 1280, 720), (0, 0, 1920, 1080)):
                created.clear()
                overlay_mod.RecordingBorderOverlay(rect)
                self.assertEqual(len(created), 4)
                for sx, sy, sw, sh in created:
                    # Every strip must be thin (3px on one axis) -> interior is 100% uncovered
                    self.assertTrue(sw == 3 or sh == 3, f"Strip too thick: {(sx, sy, sw, sh)}")
                    self.assertGreaterEqual(sx, 0)
                    self.assertGreaterEqual(sy, 0)
                    self.assertLessEqual(sx + sw, 1920)
                    self.assertLessEqual(sy + sh, 1080)

    def test_live_ffmpeg_encoding_all_formats(self) -> None:
        """Verify our exact FFmpeg encoding flags work with the installed FFmpeg binary."""
        with tempfile.TemporaryDirectory() as tmp:
            # 1. MP4 (H.264 Main Profile, 60fps CFR, faststart for instant playback & thumbnails)
            mp4_path = Path(tmp) / "test.mp4"
            res_mp4 = subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc=duration=0.5:size=320x240:rate=60",
                    "-fps_mode", "cfr", "-threads", "0",
                    "-c:v", "libx264", "-preset", "superfast", "-crf", "16",
                    "-profile:v", "main", "-pix_fmt", "yuv420p", "-g", "60",
                    "-movflags", "+faststart", str(mp4_path),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_mp4.returncode, 0, res_mp4.stderr)
            self.assertGreater(mp4_path.stat().st_size, 1000)

            # Verify MP4 decodes cleanly with zero errors (playable)
            decode_check = subprocess.run(
                ["ffmpeg", "-v", "error", "-i", str(mp4_path), "-f", "null", "-"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(decode_check.returncode, 0, decode_check.stderr)
            self.assertEqual(decode_check.stderr.strip(), "")

            # Verify MP4 metadata with ffprobe
            probe = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "stream=codec_name,pix_fmt,r_frame_rate,width,height",
                    "-of", "default=noprint_wrappers=1", str(mp4_path),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertIn("codec_name=h264", probe.stdout)
            self.assertIn("pix_fmt=yuv420p", probe.stdout)
            self.assertIn("r_frame_rate=60/1", probe.stdout)
            self.assertIn("width=320", probe.stdout)
            self.assertIn("height=240", probe.stdout)

            # 2. WebM (VP9 + row-mt)
            webm_path = Path(tmp) / "test.webm"
            res_webm = subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc=duration=0.4:size=160x120:rate=30",
                    "-fps_mode", "cfr", "-threads", "0",
                    "-c:v", "libvpx-vp9", "-crf", "20", "-b:v", "0",
                    "-deadline", "realtime", "-cpu-used", "4", "-row-mt", "1",
                    "-pix_fmt", "yuv420p", str(webm_path),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_webm.returncode, 0, res_webm.stderr)
            self.assertGreater(webm_path.stat().st_size, 500)

            # 3. 2-pass palette GIF conversion (from MP4/MKV source)
            gif_path = Path(tmp) / "test.gif"
            vf = (
                "fps=15,split[s0][s1];"
                "[s0]palettegen=stats_mode=diff[p];"
                "[s1][p]paletteuse=dither=sierra2_4a:diff_mode=rectangle"
            )
            res_gif = subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(mp4_path), "-vf", vf, "-loop", "0", str(gif_path),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_gif.returncode, 0, res_gif.stderr)
            self.assertTrue(gif_path.read_bytes().startswith(b"GIF89a"))


class TestCLIAndArgs(unittest.TestCase):
    def test_floating_bar_never_overlaps_recorded_area(self) -> None:
        bar_size = (210, 52)
        screen = (1920, 1080)

        def overlaps(rect, bx, by):
            rx, ry, rw, rh = rect
            bw, bh = bar_size
            return not (bx + bw <= rx or bx >= rx + rw or by + bh <= ry or by >= ry + rh)

        # Region in center -> placed above, zero overlap
        pos_center = app_mod.find_external_bar_position((400, 300, 800, 500), bar_size, screen)
        self.assertIsNotNone(pos_center)
        self.assertFalse(overlaps((400, 300, 800, 500), *pos_center))

        # Region at top edge -> placed below, zero overlap
        pos_top = app_mod.find_external_bar_position((200, 0, 800, 500), bar_size, screen)
        self.assertIsNotNone(pos_top)
        self.assertFalse(overlaps((200, 0, 800, 500), *pos_top))

        # Full-height region on left -> placed right, zero overlap
        pos_left = app_mod.find_external_bar_position((0, 0, 900, 1080), bar_size, screen)
        self.assertIsNotNone(pos_left)
        self.assertFalse(overlaps((0, 0, 900, 1080), *pos_left))

        # Full-height region on right -> placed left, zero overlap
        pos_right = app_mod.find_external_bar_position((900, 0, 1020, 1080), bar_size, screen)
        self.assertIsNotNone(pos_right)
        self.assertFalse(overlaps((900, 0, 1020, 1080), *pos_right))

        # Full screen -> returns None so floating bar is hidden and never recorded
        self.assertIsNone(app_mod.find_external_bar_position((0, 0, 1920, 1080), bar_size, screen))

    def test_all_cli_modes(self) -> None:
        self.assertTrue(app_mod.parse_args(["--screenshot-area"]).screenshot_area)
        self.assertTrue(app_mod.parse_args(["--screenshot-window"]).screenshot_window)
        self.assertTrue(app_mod.parse_args(["--screenshot-full"]).screenshot_full)
        self.assertTrue(app_mod.parse_args(["--record-area"]).record_area)
        self.assertTrue(app_mod.parse_args(["--record-window"]).record_window)
        self.assertTrue(app_mod.parse_args(["--record-full"]).record_full)
        self.assertTrue(app_mod.parse_args(["--stop-recording"]).stop_recording)
        self.assertTrue(app_mod.parse_args(["--settings"]).settings)

        # Mutually exclusive flags must fail cleanly
        with self.assertRaises(SystemExit):
            app_mod.parse_args(["--screenshot-area", "--record-area"])


if __name__ == "__main__":
    unittest.main()
