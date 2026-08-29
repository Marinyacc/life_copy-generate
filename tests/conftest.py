from __future__ import annotations

import base64
import math
import struct
import sys
import wave
import zlib
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if SRC.exists():
    sys.path.insert(0, str(SRC))


def make_silent_wav(
    path: Path,
    *,
    duration_seconds: float = 1.0,
    sample_rate: int = 44100,
    channels: int = 1,
    sample_width: int = 2,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame_count = int(duration_seconds * sample_rate)
    silence = b"\x00\x00" * frame_count
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(sample_width)
        handle.setframerate(sample_rate)
        handle.writeframes(silence)
    return path


def make_sine_wav(
    path: Path,
    *,
    duration_seconds: float = 1.0,
    sample_rate: int = 44100,
    frequency: float = 440.0,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame_count = int(duration_seconds * sample_rate)
    frames = bytearray()
    for index in range(frame_count):
        value = int(32767 * 0.2 * math.sin(2 * math.pi * frequency * index / sample_rate))
        frames.extend(struct.pack("<h", value))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(frames))
    return path


def make_png(
    path: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    color: tuple[int, int, int] = (24, 32, 48),
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + bytes(color) * width for _ in range(height))
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)
    return path


@pytest.fixture
def sample_image(tmp_path: Path) -> Path:
    return make_png(tmp_path / "sample_1920x1080.png")


@pytest.fixture
def sample_wav(tmp_path: Path) -> Path:
    return make_silent_wav(tmp_path / "sample_narration.wav", duration_seconds=2.0)


@pytest.fixture
def sample_bgm(tmp_path: Path) -> Path:
    return make_silent_wav(tmp_path / "calm__sample.wav", duration_seconds=3.0)


@pytest.fixture
def valid_script_dict() -> dict[str, object]:
    return {
        "video_id": "provider-value",
        "title": "如果人生可以重来一次",
        "hook": "如果人生是一个可以重新进入的副本，你会从哪一天开始改写结局？而这一次，你想先改变什么？",
        "chapters": [
            {
                "index": 1,
                "heading": "第一周目",
                "narration": "这是第一章节的旁白。" * 42,
                "image_prompt": "一个少年站在迷雾中的时间之门前面，电影级光影，安静，有叙事感，空间深邃而克制沉稳",
                "bgm_mood": "mysterious",
            },
            {
                "index": 2,
                "heading": "第二周目",
                "narration": "这是第二章节的旁白。" * 42,
                "image_prompt": "雨夜街角，行人撑伞经过，远处霓虹在积水里倒映，电影级光影，安静，有叙事感，冷暖交织",
                "bgm_mood": "calm",
            },
            {
                "index": 3,
                "heading": "第三周目",
                "narration": "这是第三章节的旁白。" * 42,
                "image_prompt": "黎明时分的山顶，云层裂开一道金色光线，电影级光影，安静，有叙事感，视野开阔而辽远",
                "bgm_mood": "warm",
            },
        ],
        "ending": "真正的人生副本没有存档点，但每一个选择都在改变下一局，而这一刻就是新的开始。",
        "tags": ["人生副本"],
    }


@pytest.fixture
def valid_shot_dicts() -> list[dict[str, object]]:
    return [
        {
            "shot_id": f"shot_{index:03d}",
            "chapter_index": ((index - 1) // 20) + 1,
            "index": index,
            "narration": f"第{index}个分镜的旁白。",
            "image_prompt": f"第{index}个分镜的画面描述，电影级光影，安静，有叙事感",
            "bgm_mood": "calm",
        }
        for index in range(1, 61)
    ]


@pytest.fixture
def fixture_dir() -> Path:
    return Path(__file__).parent / "fixtures"
