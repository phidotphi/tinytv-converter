"""End-to-end conversion tests: real ffmpeg, outputs validated against
the firmware's actual acceptance rules."""

import json
import subprocess
import threading

import pytest

from tinytv_converter.avicheck import check_avi
from tinytv_converter.convert import (
    ConversionCancelled,
    ConversionError,
    convert,
)
from tinytv_converter.ffmpeg_cmds import FFPROBE
from tinytv_converter.probe import normalize_gain_db, probe
from tinytv_converter.specs import (
    SPECS,
    TSV_AUDIO_SAMPLES_PER_FRAME,
    TSV_FPS,
    OutputFormat,
    ScalingMode,
    TVModel,
)


def ffprobe_json(path):
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, check=True).stdout
    return json.loads(out)


@pytest.mark.parametrize("model", [TVModel.TINYTV_2, TVModel.TINYTV_MINI,
                                   TVModel.TINYTV_DIY])
def test_avi_output_accepted_by_firmware_rules(sample_video, tmp_path, model):
    out = tmp_path / f"{model.value}.avi"
    progress_values = []
    convert(sample_video, out, model, OutputFormat.AVI, ScalingMode.CONTAIN,
            progress=progress_values.append)

    spec = SPECS[model]
    data = ffprobe_json(out)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    audio = next(s for s in data["streams"] if s["codec_type"] == "audio")
    assert video["codec_name"] == "mjpeg"
    assert (video["width"], video["height"]) == (spec.width, spec.height)
    assert video["index"] == 0 and audio["index"] == 1
    assert audio["codec_name"] == "pcm_u8"
    assert int(audio["sample_rate"]) == 10000
    assert audio["channels"] == 1

    report = check_avi(str(out), model)
    assert report.ok, report.problems
    assert report.fps == 24
    assert report.has_idx1
    assert report.max_audio_chunk <= 512
    assert report.video_chunks >= 24 * 2  # ~3s at 24fps

    assert progress_values and progress_values[-1] == 1.0
    assert progress_values == sorted(progress_values)


def test_avi_from_audioless_input(silent_video, tmp_path):
    out = tmp_path / "silent.avi"
    convert(silent_video, out, TVModel.TINYTV_2, OutputFormat.AVI,
            normalize=True)  # normalize must not blow up without audio
    report = check_avi(str(out), TVModel.TINYTV_2)
    assert report.ok, report.problems


def test_tsv_output_layout(sample_video, tmp_path):
    out = tmp_path / "kit.tsv"
    convert(sample_video, out, TVModel.TINYTV_DIY, OutputFormat.TSV,
            ScalingMode.FILL)
    spec = SPECS[TVModel.TINYTV_DIY]
    frame_size = spec.width * spec.height * 2 + TSV_AUDIO_SAMPLES_PER_FRAME * 2
    size = out.stat().st_size
    assert size % frame_size == 0, "TSV must be whole frames"
    frames = size // frame_size
    assert abs(frames - 3 * TSV_FPS) <= 3  # ~3s at 30fps

    # every audio sample must fit in 10 bits
    with open(out, "rb") as f:
        raw = f.read(frame_size)
    audio = raw[spec.width * spec.height * 2:]
    for i in range(0, len(audio), 2):
        sample = int.from_bytes(audio[i:i + 2], "little")
        assert sample <= 0x3FF


def test_mp4_output(sample_video, tmp_path):
    out = tmp_path / "tv2.mp4"
    convert(sample_video, out, TVModel.TINYTV_2, OutputFormat.MP4)
    data = ffprobe_json(out)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    audio = next(s for s in data["streams"] if s["codec_type"] == "audio")
    assert video["codec_name"] == "h264"
    assert video["profile"] in ("Constrained Baseline", "Baseline")
    assert (video["width"], video["height"]) == (208, 128)
    assert audio["codec_name"] == "flac"
    assert int(audio["sample_rate"]) == 10000


def test_mp4_rejected_for_diy_kit(sample_video, tmp_path):
    with pytest.raises(ConversionError, match="does not support MP4"):
        convert(sample_video, tmp_path / "x.mp4", TVModel.TINYTV_DIY,
                OutputFormat.MP4)


def test_cancellation_removes_partial_output(sample_video, tmp_path):
    cancel = threading.Event()
    cancel.set()
    out = tmp_path / "cancelled.avi"
    with pytest.raises(ConversionCancelled):
        convert(sample_video, out, TVModel.TINYTV_2, OutputFormat.AVI,
                cancel=cancel)
    assert not out.exists()


def test_probe_and_normalize(sample_video):
    info = probe(str(sample_video))
    assert (info.width, info.height) == (320, 240)
    assert 2.5 < info.duration_s < 3.5
    assert info.has_audio
    gain = normalize_gain_db(str(sample_video))
    assert -30.0 < gain < 30.0


def test_normalized_avi_is_louder_or_equal(sample_video, tmp_path):
    quiet = tmp_path / "quiet.avi"
    normal = tmp_path / "normal.avi"
    convert(sample_video, quiet, TVModel.TINYTV_2, OutputFormat.AVI)
    convert(sample_video, normal, TVModel.TINYTV_2, OutputFormat.AVI,
            normalize=True)
    assert check_avi(str(normal), TVModel.TINYTV_2).ok
