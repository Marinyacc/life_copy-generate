from __future__ import annotations

from pydantic import BaseModel

from life_copy.config import AppConfig
from life_copy.models import Script


class Shot(BaseModel):
    shot_id: str
    chapter_index: int
    index: int
    narration: str
    image_prompt: str
    bgm_mood: str


class ShotPlanningError(Exception):
    pass


def build_shots(script: Script, config: AppConfig) -> list[Shot]:
    min_chars = config.render.min_shot_narration_chars
    max_chars = config.render.max_shot_narration_chars
    target_chars = round(
        config.render.target_shot_duration
        * config.copy.estimated_cn_chars_per_second
    )
    target_chars = min(max(target_chars, min_chars), max_chars)

    shots: list[Shot] = []
    for chapter in script.chapters:
        text = chapter.narration
        start = 0
        while start < len(text):
            end = min(start + target_chars, len(text))
            remaining = len(text) - end
            if 0 < remaining < min_chars and (end - start) + remaining <= max_chars:
                end = len(text)
            chunk = text[start:end]
            if not chunk:
                break
            index = len(shots) + 1
            shots.append(
                Shot(
                    shot_id=f"shot_{index:03d}",
                    chapter_index=chapter.index,
                    index=index,
                    narration=chunk,
                    image_prompt=(
                        f"{chapter.image_prompt}，第 {index} 个分镜，保持统一风格"
                    ),
                    bgm_mood=chapter.bgm_mood,
                )
            )
            start = end

    if len(shots) < config.render.min_shots:
        raise ShotPlanningError(
            f"分镜数 {len(shots)} 低于最小要求 {config.render.min_shots}"
        )
    if len(shots) > config.render.max_shots:
        raise ShotPlanningError(
            f"分镜数 {len(shots)} 超过最大限制 {config.render.max_shots}"
        )
    for shot in shots:
        if not (min_chars <= len(shot.narration) <= max_chars):
            raise ShotPlanningError(
                f"分镜 {shot.shot_id} 旁白长度 {len(shot.narration)} 越界"
            )
    return shots
