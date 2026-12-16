"""FFmpeg-based X11 screen recorder optimized for smooth, sharp video & GIF output."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Any, Optional

from snipping_tool.capture import (
    build_output_path,
    clamp_rect_to_screen,
    get_default_system_monitor,
)

Rect = tuple[int, int, int, int]

PID_FILE = Path(f"/tmp/snipping-tool-{os.getuid()}.recording.pid")


class ScreenRecorder:
    """Manages an FFmpeg x11grab recording process with smooth CFR encoding."""

    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._output_path: Optional[Path] = None
        self._temp_gif_source: Optional[Path] = None
        self._gif_fps: int = 20
        self._rect: Optional[Rect] = None

    @property
    def is_recording(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def output_path(self) -> Optional[Path]:
        return self._output_path

    @property
    def rect(self) -> Optional[Rect]:
        return self._rect

    def start(self, rect: Rect, rec_cfg: dict[str, Any]) -> tuple[bool, str]:
        """Start recording the given screen rectangle with smooth, high-quality settings."""
        if self.is_recording:
            return False, "A recording is already in progress."
        if not shutil.which("ffmpeg"):
            return False, "FFmpeg not found. Install it with: sudo apt install ffmpeg"

        x, y, w, h = clamp_rect_to_screen(rect)
        # H.264 / VP9 with yuv420p requires even dimensions
        w = max(2, w - (w % 2))
        h = max(2, h - (h % 2))
        self._rect = (x, y, w, h)

        fmt = str(rec_cfg.get("format", "mp4")).lower()
        fps = int(rec_cfg.get("fps", 60))
        quality = str(rec_cfg.get("quality", "high")).lower()
        audio_mode = str(rec_cfg.get("audio_mode", "none")).lower()
        audio_device = str(rec_cfg.get("audio_device", "default"))
        draw_mouse = "1" if rec_cfg.get("draw_mouse", True) else "0"
        output_dir = str(rec_cfg.get("output_dir", str(Path.home() / "Videos" / "SnippingTool")))
        pattern = str(rec_cfg.get("filename_pattern", "Recording_%Y-%m-%d_%H-%M-%S"))

        if fmt not in ("mp4", "mkv", "webm", "gif"):
            fmt = "mp4"

        self._output_path = build_output_path(output_dir, pattern, fmt)
        self._temp_gif_source = None
        display = os.environ.get("DISPLAY", ":0.0")

        # For GIF, record smoothly to a near-lossless temp MKV, then convert with 2-pass palettegen
        actual_target = self._output_path
        effective_fmt = fmt
        if fmt == "gif":
            self._gif_fps = min(fps, 24)
            self._temp_gif_source = self._output_path.with_suffix(".tmp.mkv")
            actual_target = self._temp_gif_source
            effective_fmt = "mkv_gif_tmp"

        capture_fps = self._gif_fps if fmt == "gif" else fps

        cmd: list[str] = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-thread_queue_size",
            "1024",
            "-f",
            "x11grab",
            "-draw_mouse",
            draw_mouse,
            "-framerate",
            str(capture_fps),
            "-video_size",
            f"{w}x{h}",
            "-i",
            f"{display}+{x},{y}",
        ]

        # Optional audio input (not for GIF)
        has_audio = False
        if fmt != "gif" and audio_mode != "none":
            pulse_src: Optional[str] = None
            if audio_mode == "mic":
                pulse_src = "default"
            elif audio_mode == "system":
                pulse_src = get_default_system_monitor()
            elif audio_mode == "custom" and audio_device:
                pulse_src = audio_device

            if pulse_src:
                cmd.extend(
                    [
                        "-thread_queue_size",
                        "1024",
                        "-f",
                        "pulse",
                        "-i",
                        pulse_src,
                    ]
                )
                has_audio = True

        # Constant frame rate & multithreading for smooth playback without stutter
        cmd.extend(["-fps_mode", "cfr", "-threads", "0"])

        if effective_fmt in ("mp4", "mkv"):
            preset_map = {"high": "superfast", "medium": "ultrafast", "fast": "ultrafast"}
            crf_map = {"high": "16", "medium": "20", "fast": "24"}
            cmd.extend(
                [
                    "-c:v",
                    "libx264",
                    "-preset",
                    preset_map.get(quality, "superfast"),
                    "-crf",
                    crf_map.get(quality, "16"),
                    "-profile:v",
                    "main",
                    "-pix_fmt",
                    "yuv420p",
                    "-g",
                    str(max(30, capture_fps)),
                ]
            )
            if effective_fmt == "mp4":
                cmd.extend(["-movflags", "+faststart"])
            if has_audio:
                cmd.extend(["-c:a", "aac", "-b:a", "192k", "-ar", "48000"])
        elif effective_fmt == "mkv_gif_tmp":
            cmd.extend(
                [
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-crf",
                    "14",
                    "-pix_fmt",
                    "yuv420p",
                ]
            )
        elif effective_fmt == "webm":
            crf_map = {"high": "20", "medium": "28", "fast": "34"}
            cmd.extend(
                [
                    "-c:v",
                    "libvpx-vp9",
                    "-crf",
                    crf_map.get(quality, "20"),
                    "-b:v",
                    "0",
                    "-deadline",
                    "realtime",
                    "-cpu-used",
                    "4",
                    "-row-mt",
                    "1",
                    "-pix_fmt",
                    "yuv420p",
                ]
            )
            if has_audio:
                cmd.extend(["-c:a", "libopus", "-b:a", "128k"])

        cmd.append(str(actual_target))

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
        except OSError as exc:
            self._proc = None
            return False, f"Failed to start FFmpeg: {exc}"

        try:
            PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
        except OSError:
            pass

        return True, str(self._output_path)

    def stop(self) -> tuple[bool, Optional[Path], str]:
        """Gracefully stop FFmpeg so the output file (or high-quality GIF) is finalized cleanly."""
        if self._proc is None:
            return False, None, "No active recording found."

        proc = self._proc
        out_path = self._output_path
        tmp_gif = self._temp_gif_source
        self._proc = None
        self._temp_gif_source = None

        try:
            if proc.poll() is None:
                try:
                    if proc.stdin is not None:
                        proc.stdin.write(b"q\n")
                        proc.stdin.flush()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=25)
                except subprocess.TimeoutExpired:
                    proc.send_signal(signal.SIGINT)
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.terminate()
                        proc.wait(timeout=3)
        finally:
            PID_FILE.unlink(missing_ok=True)

        err_msg = ""
        if proc.stderr is not None:
            try:
                err_msg = proc.stderr.read().decode("utf-8", errors="replace").strip()
            except OSError:
                pass

        # Convert temp MKV to crisp, smooth palette-optimized GIF
        if tmp_gif is not None and out_path is not None:
            if tmp_gif.exists() and tmp_gif.stat().st_size > 0:
                vf = (
                    f"fps={self._gif_fps},"
                    "split[s0][s1];"
                    "[s0]palettegen=stats_mode=diff[p];"
                    "[s1][p]paletteuse=dither=sierra2_4a:diff_mode=rectangle"
                )
                conv = subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-i",
                        str(tmp_gif),
                        "-vf",
                        vf,
                        "-loop",
                        "0",
                        str(out_path),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                tmp_gif.unlink(missing_ok=True)
                if conv.returncode != 0:
                    return False, out_path, conv.stderr.strip() or "Failed to convert recording to GIF."
            else:
                tmp_gif.unlink(missing_ok=True)
                return False, out_path, err_msg or "Temporary recording file is empty."

        if out_path and out_path.exists() and out_path.stat().st_size > 0:
            return True, out_path, ""
        return False, out_path, err_msg or "Recording file is empty or could not be saved."


def signal_running_recorder_to_stop() -> bool:
    """Send SIGUSR1 to an active Snipping Tool instance to stop recording."""
    if not PID_FILE.exists():
        return False
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip())
        os.kill(pid, signal.SIGUSR1)
        return True
    except (ValueError, OSError):
        PID_FILE.unlink(missing_ok=True)
        return False
