# tinytv-converter

Native Linux port of the TinyCircuits **TinyTV Converter**: converts any video into the formats the TinyTV 2, TinyTV Mini, and TinyTV DIY Kit play from their SD cards. TinyCircuits only ships Windows/macOS builds; this is the missing Linux one.

## Status

`status: live` — GUI + CLI, 17 tests green, outputs validated against the firmware's parser rules.

## What it is

The official app (github.com/TinyCircuits/TinyTVConverterApp) is a Python/Tkinter frontend over a bundled ffmpeg. This port reproduces its exact encoding pipelines (same ffmpeg arguments, same per-model specs) on top of Debian's system ffmpeg, with a PySide6 GUI and a proper CLI.

Supported outputs, matching the official converter v1.2.0:

| Device | .AVI (default) | .TSV | .MP4 (fw 1.3.0+) |
|---|---|---|---|
| TinyTV 2 | MJPEG 210x135 @24fps, 1500k | 210x135 raw | H.264 208x128 + FLAC |
| TinyTV Mini | MJPEG 64x64 @24fps, 300k | 64x64 raw | H.264 64x64 + FLAC |
| TinyTV DIY Kit | MJPEG 96x64 @24fps, 300k | 96x64 raw (native) | not supported |

All AVI audio is PCM u8 mono 10 kHz in 210-sample chunks (the firmware reads audio into a 512-byte buffer). TSV is the raw headerless format: per frame, `W*H*2` bytes of bgr565be pixels then 1024 10-bit audio samples at 30720 Hz. `avicheck.py` re-implements the firmware's AVI acceptance rules (MJPG fourcc, stream order, chunk/frame size limits, ±10 px frame tolerance) so converted files can be verified without a device: `tinytv-convert --check`.

Copy converted files to the root of the TV's SD card (TinyTV 2/Mini mount as USB storage). A file named `splash.avi` becomes the power-on splash.

## Stack

- Language: Python 3.11
- Runtime: system `ffmpeg`/`ffprobe` (Debian 5.1+), PySide6 for the GUI
- Storage: none
- External services: none

## Running

```bash
# install (venv already created)
.venv/bin/pip install -e .

# GUI
.venv/bin/tinytv-converter-gui        # or the desktop launcher "TinyTV Converter"

# CLI
.venv/bin/tinytv-convert video.mp4 -t tv2 -f avi --normalize --check
.venv/bin/tinytv-convert ~/Videos/show/ -t mini -o /media/sdcard/   # batch a folder

# tests
.venv/bin/python -m pytest
```

CLI flags: `-t tv2|mini|diy`, `-f avi|tsv|mp4`, `-s contain|cover|fill`, `-n/--normalize` (peak-based volume normalization like the official app), `-o OUTDIR`, `--check`.

## Structure

```
.
├── tinytv_converter/
│   ├── specs.py         per-model output specs + firmware constants
│   ├── ffmpeg_cmds.py   ffmpeg command builders (verbatim from official app)
│   ├── probe.py         ffprobe info + volumedetect normalization
│   ├── convert.py       conversion engine (AVI/MP4 pass, TSV interleaver)
│   ├── avicheck.py      firmware-rule validator for .avi outputs
│   ├── cli.py           tinytv-convert
│   └── gui.py           tinytv-converter-gui (PySide6)
├── tests/               unit + end-to-end (real ffmpeg, ffprobe-verified)
└── packaging/           .desktop entry + launcher
```

## Deployment

Local-only. Desktop entry installed at `~/.local/share/applications/tinytv-converter.desktop`.

## Owner / contact

- AI agent: `claude` (see `.AGENT_OWNER`)
- Human: phidotphi
- GitHub: `phidotphi/tinytv-converter` (set after first push)
