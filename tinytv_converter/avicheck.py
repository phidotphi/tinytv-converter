"""Validate an AVI against the TinyTV firmware's parser constraints.

The firmware (SD_AVI.ino) is not a general AVI player: it hardcodes
stream ids (video=00dc, audio=01wb), reads audio chunks into a 512-byte
buffer, truncates JPEG frames larger than VIDEOBUF_SIZE, requires MJPG,
and accepts the frame size only within +/-10 px of the panel size.
This module re-implements those checks so a converted file can be
verified without a device.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from .specs import SPECS, ModelSpec, TVModel

FIRMWARE_AUDIO_CHUNK_MAX = 512
FIRMWARE_FRAME_TOLERANCE_PX = 10
FIRMWARE_MAX_HEADER_CHUNKS = 50


@dataclass
class AviReport:
    width: int = 0
    height: int = 0
    fps: float = 0.0
    video_fourcc: str = ""
    total_frames: int = 0
    audio_rate: int = 0
    video_chunks: int = 0
    audio_chunks: int = 0
    max_video_chunk: int = 0
    max_audio_chunk: int = 0
    has_idx1: bool = False
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def check_avi(path: str, model: TVModel) -> AviReport:
    spec = SPECS[model]
    report = AviReport()
    with open(path, "rb") as f:
        data = f.read()

    if data[:4] != b"RIFF" or data[8:12] != b"AVI ":
        report.problems.append("not a RIFF/AVI file")
        return report

    _parse_headers(data, report)
    _walk_movi(data, report)
    _apply_firmware_rules(report, spec)
    return report


def _parse_headers(data: bytes, report: AviReport) -> None:
    pos, end = 12, len(data)
    chunks_scanned = 0
    stream_index = -1
    while pos + 8 <= end:
        fourcc = data[pos:pos + 4]
        size = struct.unpack_from("<I", data, pos + 4)[0]
        if fourcc == b"LIST":
            list_type = data[pos + 8:pos + 12]
            if list_type == b"movi":
                return
            if list_type == b"strl":
                stream_index += 1
            pos += 12  # descend into the list
            continue
        chunks_scanned += 1
        if chunks_scanned > FIRMWARE_MAX_HEADER_CHUNKS:
            report.problems.append(
                f"more than {FIRMWARE_MAX_HEADER_CHUNKS} chunks before movi; "
                "firmware gives up scanning")
            return
        body = data[pos + 8:pos + 8 + size]
        if fourcc == b"avih" and size >= 40:
            report.width = struct.unpack_from("<I", body, 32)[0]
            report.height = struct.unpack_from("<I", body, 36)[0]
        elif fourcc == b"strh" and size >= 32:
            stream_type = body[0:4]
            scale = struct.unpack_from("<I", body, 20)[0]
            rate = struct.unpack_from("<I", body, 24)[0]
            length = struct.unpack_from("<I", body, 32)[0] if size >= 36 else 0
            if stream_type == b"vids":
                report.video_fourcc = body[4:8].decode("ascii", "replace")
                # firmware reads dwRate as integer fps, assuming dwScale == 1
                report.fps = rate / scale if scale else 0.0
                if scale != 1:
                    report.problems.append(
                        f"video dwScale={scale} (firmware assumes 1, reads "
                        f"dwRate={rate} as fps)")
                report.total_frames = length
                if stream_index != 0:
                    report.problems.append(
                        f"video is stream {stream_index}, firmware requires "
                        "stream 0 (chunk id 00dc)")
            elif stream_type == b"auds":
                report.audio_rate = rate // scale if scale else rate
                if stream_index != 1:
                    report.problems.append(
                        f"audio is stream {stream_index}, firmware requires "
                        "stream 1 (chunk id 01wb)")
        pos += 8 + size + (size & 1)


def _walk_movi(data: bytes, report: AviReport) -> None:
    pos, end = 12, len(data)
    in_movi_until = -1
    while pos + 8 <= end:
        fourcc = data[pos:pos + 4]
        size = struct.unpack_from("<I", data, pos + 4)[0]
        if fourcc == b"RIFF":  # AVIX continuation
            pos += 12
            continue
        if fourcc == b"LIST":
            if data[pos + 8:pos + 12] == b"movi":
                in_movi_until = pos + 8 + size
                pos += 12
                continue
            pos += 12
            continue
        if fourcc == b"idx1":
            report.has_idx1 = True
        elif pos < in_movi_until:
            if fourcc == b"00dc":
                report.video_chunks += 1
                report.max_video_chunk = max(report.max_video_chunk, size)
            elif fourcc == b"01wb":
                report.audio_chunks += 1
                report.max_audio_chunk = max(report.max_audio_chunk, size)
            elif fourcc not in (b"ix00", b"ix01", b"JUNK"):
                report.problems.append(
                    f"unexpected chunk {fourcc!r} inside movi")
        pos += 8 + size + (size & 1)


def _apply_firmware_rules(report: AviReport, spec: ModelSpec) -> None:
    if abs(report.width - spec.width) > FIRMWARE_FRAME_TOLERANCE_PX or \
       abs(report.height - spec.height) > FIRMWARE_FRAME_TOLERANCE_PX:
        report.problems.append(
            f"frame size {report.width}x{report.height} not within "
            f"{FIRMWARE_FRAME_TOLERANCE_PX}px of {spec.display_name}'s "
            f"{spec.width}x{spec.height}")
    if report.video_fourcc != "MJPG":
        report.problems.append(
            f"video handler {report.video_fourcc!r}, firmware requires MJPG")
    if report.video_chunks == 0:
        report.problems.append("no 00dc video chunks found")
    if report.max_audio_chunk > FIRMWARE_AUDIO_CHUNK_MAX:
        report.problems.append(
            f"audio chunk of {report.max_audio_chunk} bytes exceeds the "
            f"firmware's {FIRMWARE_AUDIO_CHUNK_MAX}-byte buffer")
    if report.max_video_chunk > spec.max_jpeg_frame_bytes:
        report.problems.append(
            f"JPEG frame of {report.max_video_chunk} bytes exceeds "
            f"{spec.display_name}'s {spec.max_jpeg_frame_bytes}-byte "
            "video buffer (frame would be truncated/corrupt)")
