"""ffmpeg command builders.

These mirror the official converter's FFMPEGCommands.py verbatim where
possible, so the output is byte-for-byte compatible with what the
Windows/macOS app produces (and therefore with the firmware parsers).
"""

from __future__ import annotations

import shutil

from .specs import (
    AVI_AUDIO_SAMPLES_PER_CHUNK,
    AVI_AUDIO_RATE,
    AVI_FPS,
    MP4_AUDIO_RATE,
    MP4_AUDIO_SAMPLES_PER_FRAME,
    MP4_FPS,
    TSV_AUDIO_RATE,
    ModelSpec,
    ScalingMode,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


def scale_filter(width: int, height: int, mode: ScalingMode) -> str:
    if mode is ScalingMode.FILL:
        return f"scale={width}:{height},hqdn3d"
    if mode is ScalingMode.COVER:
        return (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height}:exact=1,hqdn3d"
        )
    # CONTAIN / letterbox (official UI default)
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"format=yuv444p,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
        f"format=yuv420p,hqdn3d"
    )


def avi_command(infile: str, outfile: str, spec: ModelSpec, mode: ScalingMode,
                volume_db: float = 0.0) -> list[str]:
    return [
        FFMPEG,
        "-i", infile,
        "-r", str(AVI_FPS),
        "-pix_fmt", "yuv420p",
        "-strict", "unofficial",
        "-vf", scale_filter(spec.width, spec.height, mode),
        "-b:v", spec.avi_video_bitrate,
        "-c:v", "mjpeg",
        "-ac", "1",
        "-acodec", "pcm_u8",
        "-af", (
            f"volume={volume_db:.1f}dB,aresample={AVI_AUDIO_RATE},"
            f"aresample=async=1000,aresample=osf=u8,"
            f"asetnsamples=n={AVI_AUDIO_SAMPLES_PER_CHUNK}:p=0"
        ),
        "-y",
        outfile,
    ]


def mp4_command(infile: str, outfile: str, spec: ModelSpec, mode: ScalingMode,
                volume_db: float = 0.0) -> list[str]:
    return [
        FFMPEG,
        "-i", infile,
        "-r", str(MP4_FPS),
        "-b:v", spec.mp4_video_bitrate,
        "-bf", "0",
        "-pix_fmt", "yuv420p",
        "-profile:v", "baseline",
        "-vf", scale_filter(spec.mp4_width, spec.mp4_height, mode),
        "-tune", "fastdecode",
        "-c:v", "libx264",
        "-x264-params", "keyint=8:scenecut=0",
        "-x264opts", "ref=1",
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
        "-colorspace", "bt709",
        "-movflags", "frag_keyframe+empty_moov+separate_moof",
        "-frag_size", "8192",
        "-acodec", "flac",
        # FLAC-in-MP4 is behind -strict experimental in distro ffmpeg builds;
        # the official app bundles its own ffmpeg where this is implied.
        "-strict", "experimental",
        "-compression_level", "0",
        "-exact_rice_parameters", "0",
        "-lpc_type", "fixed",
        "-lpc_coeff_precision", "1",
        "-frame_size", str(MP4_AUDIO_SAMPLES_PER_FRAME),
        "-write_tmcd", "0",
        "-ac", "1",
        "-af", (
            f"volume={volume_db:.1f}dB,aresample={MP4_AUDIO_RATE},"
            f"aresample=async=1000,aresample=osf=u8,"
            f"asetnsamples=n={MP4_AUDIO_SAMPLES_PER_FRAME}:p=0"
        ),
        "-y",
        outfile,
    ]


def tsv_video_pipe_command(infile: str, spec: ModelSpec, mode: ScalingMode,
                           fps: int) -> list[str]:
    return [
        FFMPEG,
        "-i", infile,
        "-f", "image2pipe",
        "-r", str(fps),
        "-vf", scale_filter(spec.width, spec.height, mode),
        "-vcodec", "rawvideo",
        "-pix_fmt", "bgr565be",
        "-strict", "unofficial",
        "-f", "rawvideo",
        "-",
    ]


def tsv_audio_pipe_command(infile: str, volume_db: float = 0.0) -> list[str]:
    return [
        FFMPEG,
        "-i", infile,
        "-f", "s16le",
        "-acodec", "pcm_s16le",
        "-af", f"volume={volume_db:.1f}dB",
        "-ar", str(TSV_AUDIO_RATE),
        "-ac", "1",
        "-",
    ]


def volumedetect_command(infile: str) -> list[str]:
    return [
        FFMPEG,
        "-i", infile,
        "-vn",
        "-ac", "1",
        "-af", (
            "aresample=10000,aresample=async=1000,"
            "asetnsamples=n=210:p=0,aresample=osf=u8,volumedetect"
        ),
        "-f", "null",
        "/dev/null",
    ]


def preview_frame_command(infile: str, seek_s: float, width: int, height: int,
                          mode: ScalingMode) -> list[str]:
    return [
        FFMPEG,
        "-ss", f"{seek_s:.3f}",
        "-i", infile,
        "-frames:v", "1",
        "-f", "image2pipe",
        "-vf", scale_filter(width, height, mode),
        "-pix_fmt", "rgb24",
        "-vcodec", "rawvideo",
        "-",
    ]
