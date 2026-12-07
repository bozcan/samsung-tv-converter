#!/usr/bin/env python3
"""Exercise release media binaries and production conversion commands on a Mac with GPU access."""
import argparse
import json
import platform
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

import build_cmd
import probe
import rules
from runner import Job


def execute(*args):
    return subprocess.check_output(args, stderr=subprocess.PIPE, text=True, timeout=120)


def ffprobe_json(ffprobe, path, *options):
    return json.loads(execute(ffprobe, "-v", "error", *options, "-of", "json", str(path)))


def convert(source, destination, settings, encoder=None, length=None):
    info = probe.probe(str(source))
    plan = rules.decide(info, settings)
    assert plan.needs_work, f"No conversion planned for {source}"
    cmd = build_cmd.build(str(source), plan, str(destination), encoder=encoder, length=length)
    loop = QEventLoop()
    result = []
    job = Job(cmd, info.duration, str(destination))

    def done(ok, message):
        result.append((ok, message))
        loop.quit()

    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    job.finished.connect(done)
    timer.start(120_000)
    job.start()
    if not result:
        loop.exec()
    if not result:
        job.cancel()
        job.proc.waitForFinished(5000)
        raise RuntimeError(f"Timed out converting {source}")
    if not result[0][0]:
        raise RuntimeError(f"Conversion failed: {result[0][1]}\n" + "\n".join(job.err_tail))
    return probe.probe(str(destination))


def frame_metadata(ffprobe, path):
    frames = ffprobe_json(ffprobe, path, "-select_streams", "v:0",
                          "-read_intervals", "%+#5", "-show_frames")["frames"]
    return {side_data["side_data_type"] for frame in frames for side_data in frame.get("side_data_list", [])}


def verify(app, fixtures, output):
    ffmpeg = str(app / "Contents/Helpers/ffmpeg")
    ffprobe = str(app / "Contents/Helpers/ffprobe")
    flags = execute(ffmpeg, "-hide_banner", "-buildconf")
    for flag in ("--enable-gpl", "--enable-libplacebo", "--enable-libx265", "--enable-vulkan"):
        assert flag in flags, f"Missing FFmpeg build flag: {flag}"
    assert "--enable-nonfree" not in flags
    assert execute(ffmpeg, "-version").splitlines()[0].split()[2] == execute(
        ffprobe, "-version").splitlines()[0].split()[2]

    source = output / "core.mkv"
    execute(ffmpeg, "-hide_banner", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=24",
            "-f", "lavfi", "-i", "sine=frequency=440", "-t", "0.5", "-map", "0:v", "-map", "1:a",
            "-map", "1:a", "-c:v", "mpeg4", "-c:a:0", "dca", "-c:a:1", "truehd",
            "-strict", "experimental", str(source))

    with patch("tools.ffmpeg", return_value=ffmpeg), patch("tools.ffprobe", return_value=ffprobe):
        build_cmd.detect_encoder.cache_clear()
        detected = build_cmd.detect_encoder()
        if platform.machine() == "arm64":
            assert detected == "hevc_videotoolbox", "Hardware HEVC encoding is unavailable"
        settings = rules.Settings(resolution="720p", container="mp4")
        encoders = ["libx265"]
        if detected == "hevc_videotoolbox":
            encoders.insert(0, detected)
        for encoder in encoders:
            result = convert(source, output / f"{encoder}.mp4", settings, encoder)
            assert result.video.codec == "hevc" and result.video.bit_depth == 10
            assert (result.video.width, result.video.height) == (1280, 720)
            assert [audio.codec for audio in result.audio] == ["eac3", "eac3"]
        print(f"{', '.join(encoders)}: 10-bit HEVC, downscale, DTS and TrueHD to E-AC-3")

        dovi5 = fixtures / "dovi-p5.mp4"
        assert probe.probe(str(dovi5)).video.dv_profile == 5
        converted = output / "hdr10.mkv"
        result = convert(dovi5, converted, rules.Settings(dv5_brightness="Brighter"))
        assert result.video.dv_profile is None and result.video.color_transfer == "smpte2084"
        assert result.video.bit_depth == 10
        stream = ffprobe_json(ffprobe, converted, "-select_streams", "v:0", "-show_streams")["streams"][0]
        assert stream["color_primaries"] == "bt2020" and stream["color_space"] == "bt2020nc"
        metadata = frame_metadata(ffprobe, converted)
        assert {"Mastering display metadata", "Content light level metadata"} <= metadata
        print("Dolby Vision profile 5: GPU conversion to HDR10 with mastering and light metadata")

        dovi8 = fixtures / "dv84.mov"
        assert probe.probe(str(dovi8)).video.dv_profile == 8
        assert any("Dolby Vision" in item for item in frame_metadata(ffprobe, dovi8))
        stripped = output / "stripped.mkv"
        result = convert(dovi8, stripped, rules.Settings(strip_dv=True), length=0.5)
        assert result.video.dv_profile is None and result.video.codec == "hevc"
        assert not any("Dolby Vision" in item for item in frame_metadata(ffprobe, stripped))
        print("Dolby Vision profile 8: stripped metadata while copying HEVC")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("fixtures", type=Path)
    args = parser.parse_args()
    qt = QCoreApplication([])
    with tempfile.TemporaryDirectory() as directory:
        verify(args.app.resolve(), args.fixtures.resolve(), Path(directory))
