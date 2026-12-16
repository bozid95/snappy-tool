# Contributing to Snipping Tool

Contributions, bug reports, and feature suggestions are welcome!

## Development Setup

```bash
# Run directly from source
PYTHONPATH=src python3 -m snipping_tool

# Run unit tests
PYTHONPATH=src python3 -m unittest discover -s tests -v

# Build the Debian (.deb) package
./packaging/build_deb.sh
```

## Guidelines

- Keep external dependencies minimal (prefer standard Linux Mint / GTK3 / FFmpeg packages).
- Keep the UI clean, compact, and in English.
- Verify `python3 -m unittest discover -s tests` and `./packaging/build_deb.sh` before submitting a pull request.
