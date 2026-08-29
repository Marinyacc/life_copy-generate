from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("life_copy")

import life_copy.render.ffmpeg as ffmpeg_module
from life_copy.render.ffmpeg import build_final_ffmpeg_args, find_ffmpeg_exe


def test_find_ffmpeg_exe_uses_imageio_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        ffmpeg_module.imageio_ffmpeg,
        "get_ffmpeg_exe",
        lambda: "/fake/ffmpeg.exe",
    )

    assert find_ffmpeg_exe() == Path("/fake/ffmpeg.exe")


def test_build_final_ffmpeg_args_contains_output_spec() -> None:
    args = build_final_ffmpeg_args(
        input_path=Path("input.mp4"),
        output_path=Path("output.mp4"),
        video_codec="libx264",
        audio_codec="aac",
        crf=18,
        pixel_format="yuv420p",
        fps=30,
        width=1920,
        height=1080,
        audio_bitrate="192k",
        audio_sample_rate=48000,
    )

    assert args[:2] == ["-i", "input.mp4"]
    assert "libx264" in args
    assert "aac" in args
    assert "yuv420p" in args
    assert "1920" in args
    assert "1080" in args
    assert "output.mp4" in args

