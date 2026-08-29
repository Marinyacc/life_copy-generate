from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from life_copy.config import AppConfig
from life_copy.render.shot_planner import Shot


class Scene(BaseModel):
    scene_id: str
    kind: Literal["intro", "shot", "ending"]
    image_path: Path | None = None
    narration_path: Path | None = None
    text: str = ""
    bgm_mood: str = "calm"
    duration_seconds: float
    start_seconds: float


class Timeline(BaseModel):
    scenes: list[Scene]
    final_duration_seconds: float
    bgm_path: Path | None = None
    subtitle_path: Path | None = None


def build_timeline(
    shots: list[Shot],
    durations: dict[str, float] | None,
    config: AppConfig,
    *,
    hook: str = "",
    ending: str = "",
    work_dir: str | Path | None = None,
) -> Timeline:
    work = Path(work_dir) if work_dir is not None else None
    durations = durations or {}

    def audio_dir(name: str) -> Path | None:
        return work / "audio" / name if work is not None else None

    intro_duration = max(
        config.render.intro_duration,
        durations.get("hook", 0.0) + config.render.max_tail_padding,
    )
    shot_durations: list[float] = []
    for shot in shots:
        audio = durations.get(f"shot_{shot.index:03d}", 0.0)
        shot_durations.append(
            max(
                config.render.min_shot_duration,
                audio + config.render.max_tail_padding,
            )
        )
    ending_duration = max(
        config.render.ending_duration,
        durations.get("ending", 0.0) + config.render.max_tail_padding,
    )

    all_durations = [intro_duration, *shot_durations, ending_duration]
    count = len(all_durations)
    transition = config.render.transition_duration
    starts: list[float] = []
    accumulated = 0.0
    for index, duration in enumerate(all_durations):
        starts.append(accumulated - index * transition)
        accumulated += duration
    final_duration = accumulated - (count - 1) * transition

    scenes: list[Scene] = []
    scenes.append(
        Scene(
            scene_id="intro",
            kind="intro",
            narration_path=audio_dir("narration_hook.wav"),
            text=hook,
            bgm_mood="calm",
            duration_seconds=intro_duration,
            start_seconds=starts[0],
        )
    )
    for offset, shot in enumerate(shots, start=1):
        scenes.append(
            Scene(
                scene_id=f"shot_{shot.index:03d}",
                kind="shot",
                image_path=(
                    work / "images" / f"shot_{shot.index:03d}.jpg"
                    if work is not None
                    else None
                ),
                narration_path=audio_dir(f"narration_shot_{shot.index:03d}.wav"),
                text=shot.narration,
                bgm_mood=shot.bgm_mood,
                duration_seconds=shot_durations[offset - 1],
                start_seconds=starts[offset],
            )
        )
    scenes.append(
        Scene(
            scene_id="ending",
            kind="ending",
            narration_path=audio_dir("narration_ending.wav"),
            text=ending,
            bgm_mood=shots[-1].bgm_mood if shots else "calm",
            duration_seconds=ending_duration,
            start_seconds=starts[-1],
        )
    )
    return Timeline(scenes=scenes, final_duration_seconds=final_duration)
