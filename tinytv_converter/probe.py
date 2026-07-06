"""Input inspection helpers (ffprobe + volumedetect)."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass

from .ffmpeg_cmds import FFPROBE, volumedetect_command


@dataclass(frozen=True)
class VideoInfo:
    duration_s: float
    width: int
    height: int
    fps: float
    has_audio: bool


def probe(infile: str) -> VideoInfo:
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", infile],
        capture_output=True, text=True, check=True,
    ).stdout
    data = json.loads(out)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    if video is None:
        raise ValueError(f"No video stream in {infile}")
    has_audio = any(s["codec_type"] == "audio" for s in data["streams"])

    num, _, den = (video.get("avg_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den) if float(den or 1) else 0.0

    duration = float(
        video.get("duration")
        or data.get("format", {}).get("duration")
        or 0.0
    )
    return VideoInfo(
        duration_s=duration,
        width=int(video["width"]),
        height=int(video["height"]),
        fps=fps,
        has_audio=has_audio,
    )


_MAX_VOLUME_RE = re.compile(r"max_volume:\s*(-?[\d.]+)\s*dB")


def normalize_gain_db(infile: str) -> float:
    """Gain that brings peak to ~-0.05 * peak, like the official app.

    Runs ffmpeg volumedetect over the audio resampled the same way the
    AVI pipeline will resample it, then returns -max_volume * 0.95.
    Returns 0.0 if the file has no audio.
    """
    proc = subprocess.run(volumedetect_command(infile), capture_output=True, text=True)
    match = _MAX_VOLUME_RE.search(proc.stderr)
    if not match:
        return 0.0
    return -float(match.group(1)) * 0.95
