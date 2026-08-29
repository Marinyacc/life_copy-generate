from __future__ import annotations

import pytest

pytest.importorskip("life_copy")

from life_copy.render.subtitles import (
    SubtitleCue,
    build_ass,
    build_srt,
    split_subtitles,
)


def test_split_subtitles_uses_primary_chinese_punctuation() -> None:
    segments = split_subtitles("第一句。第二句！第三句？", max_chars=18)

    assert segments == ["第一句。", "第二句！", "第三句？"]


def test_split_subtitles_hard_wraps_long_sentence() -> None:
    text = "一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十"

    segments = split_subtitles(text, max_chars=18)

    assert all(len(segment) <= 18 for segment in segments)
    assert "".join(segments) == text


def test_build_srt_uses_comma_milliseconds_and_utf8_ready_text() -> None:
    srt = build_srt(
        [
            SubtitleCue(start_seconds=3.2, end_seconds=6.8, text="如果人生可以重来一次")
        ]
    )

    assert "00:00:03,200 --> 00:00:06,800" in srt
    assert "如果人生可以重来一次" in srt


def test_build_srt_timestamps_are_non_decreasing() -> None:
    cues = [
        SubtitleCue(0.0, 1.0, "第一句"),
        SubtitleCue(1.0, 2.0, "第二句"),
        SubtitleCue(2.0, 3.0, "第三句"),
    ]

    srt = build_srt(cues)

    assert srt.index("00:00:00,000") < srt.index("00:00:01,000")
    assert srt.index("00:00:01,000") < srt.index("00:00:02,000")


def test_build_ass_contains_resolution_margin_and_border_style() -> None:
    ass = build_ass(
        [
            SubtitleCue(0.0, 1.0, "字幕"),
        ],
        width=1920,
        height=1080,
        margin_v=86,
    )

    assert "PlayResX: 1920" in ass
    assert "PlayResY: 1080" in ass
    assert "MarginV: 86" in ass
    assert "BorderStyle: 3" in ass

