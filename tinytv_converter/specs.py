"""Per-device output specifications for the TinyTV family.

Numbers mirror the official TinyCircuits converter app
(VideoOutputSettings.py) and the constraints enforced by the
TinyCircuits-TinyTVs-Firmware AVI/TSV/MP4 parsers.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass


class TVModel(enum.Enum):
    TINYTV_2 = "tv2"
    TINYTV_MINI = "mini"
    TINYTV_DIY = "diy"


class OutputFormat(enum.Enum):
    AVI = "avi"
    TSV = "tsv"
    MP4 = "mp4"


class ScalingMode(enum.Enum):
    CONTAIN = "contain"  # letterbox (official UI default)
    COVER = "cover"      # zoom + crop
    FILL = "fill"        # stretch


@dataclass(frozen=True)
class ModelSpec:
    model: TVModel
    display_name: str
    width: int
    height: int
    avi_video_bitrate: str      # -b:v for MJPEG
    max_jpeg_frame_bytes: int   # firmware VIDEOBUF_SIZE; larger frames get truncated
    supports_mp4: bool
    mp4_width: int = 0          # H.264 needs mod-16 dimensions; differs from AVI size
    mp4_height: int = 0
    mp4_video_bitrate: str = ""


# Shared AVI audio parameters (all models)
AVI_FPS = 24
AVI_AUDIO_RATE = 10000
# Firmware reads each 01wb chunk into a 512-byte buffer; the official
# converter emits 210 u8 samples per chunk via asetnsamples.
AVI_AUDIO_SAMPLES_PER_CHUNK = 210

# TSV format constants (raw headerless stream)
TSV_FPS = 30
TSV_AUDIO_SAMPLES_PER_FRAME = 1024
TSV_AUDIO_RATE = TSV_FPS * TSV_AUDIO_SAMPLES_PER_FRAME  # 30720 Hz

# MP4 shared audio parameters
MP4_FPS = 24
MP4_AUDIO_RATE = 10000
MP4_AUDIO_SAMPLES_PER_FRAME = 512

SPECS: dict[TVModel, ModelSpec] = {
    TVModel.TINYTV_2: ModelSpec(
        model=TVModel.TINYTV_2,
        display_name="TinyTV 2",
        width=210,
        height=135,
        avi_video_bitrate="1500k",
        max_jpeg_frame_bytes=20 * 1024,
        supports_mp4=True,
        mp4_width=208,
        mp4_height=128,
        mp4_video_bitrate="94208",
    ),
    TVModel.TINYTV_MINI: ModelSpec(
        model=TVModel.TINYTV_MINI,
        display_name="TinyTV Mini",
        width=64,
        height=64,
        avi_video_bitrate="300k",
        max_jpeg_frame_bytes=20 * 1024,
        supports_mp4=True,
        mp4_width=64,
        mp4_height=64,
        mp4_video_bitrate="94208",
    ),
    TVModel.TINYTV_DIY: ModelSpec(
        model=TVModel.TINYTV_DIY,
        display_name="TinyTV DIY Kit",
        width=96,
        height=64,
        avi_video_bitrate="300k",
        max_jpeg_frame_bytes=3 * 1024,
        supports_mp4=False,
    ),
}

INPUT_EXTENSIONS = {".mp4", ".mov", ".mpg", ".mpeg", ".avi", ".gif", ".mkv", ".webm", ".m4v"}


def output_size(spec: ModelSpec, fmt: OutputFormat) -> tuple[int, int]:
    if fmt is OutputFormat.MP4:
        return spec.mp4_width, spec.mp4_height
    return spec.width, spec.height


def estimate_output_bytes(spec: ModelSpec, fmt: OutputFormat, duration_s: float) -> int:
    """Rough output size estimate, for display only."""
    if fmt is OutputFormat.TSV:
        per_frame = spec.width * spec.height * 2 + TSV_AUDIO_SAMPLES_PER_FRAME * 2
        return int(per_frame * TSV_FPS * duration_s)
    if fmt is OutputFormat.MP4:
        return int((int(spec.mp4_video_bitrate) / 8 + MP4_AUDIO_RATE) * duration_s)
    bitrate = int(spec.avi_video_bitrate.rstrip("k")) * 1000
    return int((bitrate / 8 + AVI_AUDIO_RATE) * duration_s)
