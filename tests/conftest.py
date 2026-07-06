import subprocess
from pathlib import Path

import pytest

from tinytv_converter.ffmpeg_cmds import FFMPEG


@pytest.fixture(scope="session")
def sample_video(tmp_path_factory) -> Path:
    """3s 320x240 test video with a 440 Hz tone, H.264 + AAC in MP4."""
    path = tmp_path_factory.mktemp("media") / "sample.mp4"
    subprocess.run(
        [FFMPEG, "-y", "-v", "error",
         "-f", "lavfi", "-i", "testsrc2=duration=3:size=320x240:rate=30",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
         "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", str(path)],
        check=True,
    )
    return path


@pytest.fixture(scope="session")
def silent_video(tmp_path_factory) -> Path:
    """2s video with no audio stream."""
    path = tmp_path_factory.mktemp("media") / "silent.mp4"
    subprocess.run(
        [FFMPEG, "-y", "-v", "error",
         "-f", "lavfi", "-i", "testsrc2=duration=2:size=160x120:rate=30",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )
    return path
