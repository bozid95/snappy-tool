# Snipping Tool

A lightweight, native **Screenshot & Smooth 60 FPS Screen Recorder** for **Linux Mint (Cinnamon / X11)**, packaged as a `.deb`.

## Features

- **Screenshot**: Region (drag overlay), Window (click any window), and Full Screen.
  - Sharp output: **PNG (lossless)**, **JPEG**, and **WebP** (default quality `95`).
  - Auto-save, auto-copy to clipboard, preview window, _Save As…_, and _Show in Folder_.
- **Smooth Screen Recorder**: Region, Window, and Full Screen.
  - Default **60 FPS**, **Constant Frame Rate (CFR)**, **H.264 High Profile (CRF 16)**, and **BT.709** color accuracy.
  - Formats: **MP4 (H.264)**, **MKV (H.264)**, **WebM (VP9)**, and **GIF** (2-pass `palettegen` for crisp color palettes).
  - Audio options: **Muted**, **Microphone**, **System Audio**, or a specific PulseAudio/PipeWire device.
  - Click-through recording border, draggable floating Stop bar, and native System Tray icon (`XApp`).
- **Global Custom Shortcuts (Cinnamon)**:
  - Configure keybindings in **Preferences → Shortcuts** and apply them directly to Linux Mint Cinnamon (`gsettings`).

## Project Structure

```text
snipping-tools/
├── data/
│   ├── applications/snipping-tool.desktop
│   └── icons/snipping-tool.svg
├── packaging/
│   └── build_deb.sh
├── src/
│   └── snipping_tool/
├── tests/
│   └── test_core.py
├── CONTRIBUTING.md
├── LICENSE
├── pyproject.toml
└── README.md
```

## Build & Install (`.deb`)

```bash
./packaging/build_deb.sh
sudo dpkg -i ./dist/snipping-tool_1.0.0_all.deb
sudo apt-get install -f -y
```

Installing the `.deb` automatically registers **Snappy Tool** in your Linux Mint Application Menu (_Graphics_, _Sound & Video_, and _Accessories_).

## Flatpak / Flathub

Flatpak & AppStream metadata files are included in:

- `data/metainfo/io.github.bozid95.SnappyTool.metainfo.xml`
- `packaging/flatpak/io.github.bozid95.SnappyTool.yml`

```bash
flatpak-builder --user --install --force-clean build-flatpak packaging/flatpak/io.github.bozid95.SnappyTool.yml
flatpak run io.github.bozid95.SnappyTool
```

## Run from Source & Test

```bash
PYTHONPATH=src python3 -m snipping_tool
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

MIT License — see [LICENSE](LICENSE).
