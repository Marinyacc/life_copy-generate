from __future__ import annotations

import re
from dataclasses import dataclass

from life_copy.config import AppConfig
from life_copy.render.timeline import Timeline


@dataclass
class SubtitleCue:
    start_seconds: float
    end_seconds: float
    text: str


PRIMARY_PUNCTUATION = "。！？；…"
SECONDARY_PUNCTUATION = "，、："


def _split_keep(text: str, punctuation: str) -> list[str]:
    parts = re.split(f"([{punctuation}])", text)
    units: list[str] = []
    for index in range(0, len(parts) - 1, 2):
        units.append(parts[index] + parts[index + 1])
    if len(parts) % 2 == 1 and parts[-1]:
        units.append(parts[-1])
    return [unit for unit in units if unit]


def split_subtitles(text: str, max_chars: int) -> list[str]:
    primary = _split_keep(text, PRIMARY_PUNCTUATION)
    units: list[str] = []
    for part in primary:
        if len(part) <= max_chars:
            units.append(part)
            continue
        secondary = _split_keep(part, SECONDARY_PUNCTUATION)
        units.extend(secondary)

    result: list[str] = []
    for unit in units:
        if len(unit) <= max_chars:
            result.append(unit)
            continue
        for start in range(0, len(unit), max_chars):
            result.append(unit[start : start + max_chars])
    return result


def format_srt_timestamp(seconds: float) -> str:
    total_ms = int(round(seconds * 1000))
    hours, remainder = divmod(total_ms, 3600000)
    minutes, remainder = divmod(remainder, 60000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def format_ass_timestamp(seconds: float) -> str:
    centiseconds = max(0, int(round(seconds * 100)))
    hours, remainder = divmod(centiseconds, 360000)
    minutes, remainder = divmod(remainder, 6000)
    secs, centis = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def build_srt(cues: list[SubtitleCue]) -> str:
    lines: list[str] = []
    for index, cue in enumerate(cues, start=1):
        lines.append(str(index))
        lines.append(
            f"{format_srt_timestamp(cue.start_seconds)} --> "
            f"{format_srt_timestamp(cue.end_seconds)}"
        )
        lines.append(cue.text)
        lines.append("")
    return "\n".join(lines)


def build_ass(
    cues: list[SubtitleCue],
    *,
    width: int,
    height: int,
    margin_v: int,
    fontsize: int = 52,
    fontname: str = "Microsoft YaHei",
) -> str:
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
; MarginV: {margin_v}
; BorderStyle: 3
Style: Default,{fontname},{fontsize},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,3,3,1,2,80,80,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    for cue in cues:
        text = cue.text.replace("\n", "\\N").replace("{", "\\{").replace("}", "\\}")
        events.append(
            f"Dialogue: 0,{format_ass_timestamp(cue.start_seconds)},"
            f"{format_ass_timestamp(cue.end_seconds)},Default,,0,0,0,,{text}"
        )
    return header + "\n".join(events) + "\n"


def build_subtitle_cues(
    timeline: Timeline, config: AppConfig, offset_seconds: float = 0.2
) -> list[SubtitleCue]:
    cues: list[SubtitleCue] = []
    for scene in timeline.scenes:
        if not scene.text:
            continue
        segments = split_subtitles(
            scene.text, config.render.subtitle_max_chars_per_line
        )
        total_chars = len(scene.text)
        audio_duration = max(
            0.0, scene.duration_seconds - config.render.max_tail_padding
        )
        if audio_duration <= 0:
            audio_duration = scene.duration_seconds
        consumed = 0
        for segment in segments:
            segment_chars = len(segment)
            start = scene.start_seconds + offset_seconds + (
                consumed / total_chars * audio_duration
                if total_chars
                else 0.0
            )
            end = scene.start_seconds + offset_seconds + (
                (consumed + segment_chars) / total_chars * audio_duration
                if total_chars
                else 0.0
            )
            if end <= start:
                end = start + 0.2
            cues.append(
                SubtitleCue(
                    start_seconds=round(start, 3),
                    end_seconds=round(end, 3),
                    text=segment,
                )
            )
            consumed += segment_chars
    return cues
