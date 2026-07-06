"""Unit tests: command builders must match the official app's arguments."""

from tinytv_converter import ffmpeg_cmds
from tinytv_converter.specs import SPECS, ScalingMode, TVModel


def test_avi_command_matches_official():
    spec = SPECS[TVModel.TINYTV_2]
    cmd = ffmpeg_cmds.avi_command("in.mp4", "out.avi", spec,
                                  ScalingMode.CONTAIN, volume_db=0.0)
    assert cmd[1:] == [
        "-i", "in.mp4",
        "-r", "24",
        "-pix_fmt", "yuv420p",
        "-strict", "unofficial",
        "-vf", ("scale=210:135:force_original_aspect_ratio=decrease,"
                "format=yuv444p,pad=210:135:(ow-iw)/2:(oh-ih)/2,"
                "format=yuv420p,hqdn3d"),
        "-b:v", "1500k",
        "-c:v", "mjpeg",
        "-ac", "1",
        "-acodec", "pcm_u8",
        "-af", ("volume=0.0dB,aresample=10000,aresample=async=1000,"
                "aresample=osf=u8,asetnsamples=n=210:p=0"),
        "-y", "out.avi",
    ]


def test_scale_filters():
    assert ffmpeg_cmds.scale_filter(64, 64, ScalingMode.FILL) == \
        "scale=64:64,hqdn3d"
    assert ffmpeg_cmds.scale_filter(64, 64, ScalingMode.COVER) == \
        ("scale=64:64:force_original_aspect_ratio=increase,"
         "crop=64:64:exact=1,hqdn3d")


def test_mini_avi_bitrate():
    spec = SPECS[TVModel.TINYTV_MINI]
    cmd = ffmpeg_cmds.avi_command("a", "b", spec, ScalingMode.FILL)
    assert cmd[cmd.index("-b:v") + 1] == "300k"


def test_mp4_command_core_flags():
    spec = SPECS[TVModel.TINYTV_2]
    cmd = ffmpeg_cmds.mp4_command("in.mp4", "out.mp4", spec, ScalingMode.FILL)
    assert cmd[cmd.index("-b:v") + 1] == "94208"
    assert cmd[cmd.index("-profile:v") + 1] == "baseline"
    assert cmd[cmd.index("-vf") + 1] == "scale=208:128,hqdn3d"  # mod-16 size
    assert cmd[cmd.index("-movflags") + 1] == \
        "frag_keyframe+empty_moov+separate_moof"
    assert cmd[cmd.index("-acodec") + 1] == "flac"


def test_volume_is_formatted_one_decimal():
    spec = SPECS[TVModel.TINYTV_2]
    cmd = ffmpeg_cmds.avi_command("a", "b", spec, ScalingMode.FILL,
                                  volume_db=3.14159)
    af = cmd[cmd.index("-af") + 1]
    assert af.startswith("volume=3.1dB,")
