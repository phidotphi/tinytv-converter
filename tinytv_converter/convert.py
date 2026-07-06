"""Conversion engine: AVI / MP4 (single ffmpeg pass) and TSV (raw interleave)."""

from __future__ import annotations

import array
import contextlib
import os
import re
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from . import ffmpeg_cmds
from .probe import normalize_gain_db, probe
from .specs import (
    SPECS,
    TSV_AUDIO_SAMPLES_PER_FRAME,
    TSV_FPS,
    ModelSpec,
    OutputFormat,
    ScalingMode,
    TVModel,
)

ProgressCallback = Callable[[float], None]  # 0.0 .. 1.0


class ConversionError(RuntimeError):
    pass


class ConversionCancelled(Exception):
    pass


_TIME_RE = re.compile(r"out_time_us=(\d+)")


def convert(
    infile: str | os.PathLike,
    outfile: str | os.PathLike,
    model: TVModel,
    fmt: OutputFormat,
    mode: ScalingMode = ScalingMode.CONTAIN,
    normalize: bool = False,
    progress: ProgressCallback | None = None,
    cancel: threading.Event | None = None,
) -> Path:
    """Convert one video. Raises ConversionError / ConversionCancelled."""
    infile, outfile = str(infile), Path(outfile)
    spec = SPECS[model]
    if fmt is OutputFormat.MP4 and not spec.supports_mp4:
        raise ConversionError(f"{spec.display_name} does not support MP4 output")

    info = probe(infile)
    volume_db = normalize_gain_db(infile) if (normalize and info.has_audio) else 0.0
    outfile.parent.mkdir(parents=True, exist_ok=True)

    try:
        if fmt is OutputFormat.TSV:
            _convert_tsv(infile, outfile, spec, mode, volume_db,
                         info.duration_s, progress, cancel)
        else:
            cmd_builder = (ffmpeg_cmds.avi_command if fmt is OutputFormat.AVI
                           else ffmpeg_cmds.mp4_command)
            cmd = cmd_builder(infile, str(outfile), spec, mode, volume_db)
            _run_ffmpeg_with_progress(cmd, info.duration_s, progress, cancel)
    except BaseException:
        with contextlib.suppress(OSError):
            outfile.unlink()
        raise
    if progress:
        progress(1.0)
    return outfile


def _run_ffmpeg_with_progress(
    cmd: list[str],
    duration_s: float,
    progress: ProgressCallback | None,
    cancel: threading.Event | None,
) -> None:
    # -progress on stdout leaves the official command untouched while
    # giving us machine-readable out_time_us lines.
    cmd = [cmd[0], "-hide_banner", "-nostats", "-progress", "pipe:1"] + cmd[1:]
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        for line in proc.stdout:
            if cancel is not None and cancel.is_set():
                raise ConversionCancelled()
            m = _TIME_RE.search(line)
            if m and progress and duration_s > 0:
                progress(min(int(m.group(1)) / 1e6 / duration_s, 0.999))
        stderr = proc.stderr.read()
        if proc.wait() != 0:
            raise ConversionError(_tail(stderr))
    finally:
        _terminate(proc)


def _convert_tsv(
    infile: str,
    outfile: Path,
    spec: ModelSpec,
    mode: ScalingMode,
    volume_db: float,
    duration_s: float,
    progress: ProgressCallback | None,
    cancel: threading.Event | None,
) -> None:
    """Interleave raw bgr565be frames with 10-bit audio, TSV layout:
    per frame W*H*2 bytes of video then 1024 u16le audio samples."""
    frame_bytes = spec.width * spec.height * 2
    audio_bytes = TSV_AUDIO_SAMPLES_PER_FRAME * 2
    total_frames = max(int(duration_s * TSV_FPS), 1)

    vproc = subprocess.Popen(
        ffmpeg_cmds.tsv_video_pipe_command(infile, spec, mode, TSV_FPS),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    aproc = subprocess.Popen(
        ffmpeg_cmds.tsv_audio_pipe_command(infile, volume_db),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    frames = 0
    try:
        with open(outfile, "wb") as out:
            while True:
                if cancel is not None and cancel.is_set():
                    raise ConversionCancelled()
                frame = _read_exact(vproc.stdout, frame_bytes)
                if len(frame) < frame_bytes:
                    break  # video EOF ends the file, like the official app
                audio = _read_exact(aproc.stdout, audio_bytes)
                audio = audio.ljust(audio_bytes, b"\x00")  # zero-pad audio EOF
                out.write(frame)
                out.write(_to_10bit(audio))
                frames += 1
                if progress:
                    progress(min(frames / total_frames, 0.999))
        if vproc.wait() != 0:
            raise ConversionError("ffmpeg video pipe failed")
        if frames == 0:
            raise ConversionError("no frames produced")
    finally:
        _terminate(vproc)
        _terminate(aproc)


def _to_10bit(s16le: bytes) -> bytes:
    """s16le -> unsigned 10-bit stored as u16le: ((s + 0x8000) >> 6) & 0x3FF."""
    samples = array.array("h")
    samples.frombytes(s16le)
    if sys.byteorder == "big":
        samples.byteswap()
    out = array.array("H", (((s + 0x8000) >> 6) & 0x3FF for s in samples))
    if sys.byteorder == "big":
        out.byteswap()
    return out.tobytes()


def _read_exact(stream, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def _terminate(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    for stream in (proc.stdout, proc.stderr):
        if stream:
            with contextlib.suppress(OSError):
                stream.close()


def _tail(text: str, lines: int = 8) -> str:
    return "\n".join((text or "ffmpeg failed").strip().splitlines()[-lines:])
