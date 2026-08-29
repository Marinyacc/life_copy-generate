from __future__ import annotations

import re
from typing import Any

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


_SENTENCE_BOUNDARY = re.compile(r"(?<=[。！？；!?;])")
_CLAUSE_BOUNDARY = re.compile(r"(?<=[，、：])")
_COMPOSITIONS = (
    "远景建立空间，主体置于黄金分割点",
    "中景表现人物动作与环境关系",
    "近景强调手部或物件细节",
    "低角度仰拍，突出情绪张力",
    "高角度俯拍，形成命运审视感",
    "前景遮挡构图，增强画面层次",
    "对称构图，强化副本选择感",
    "特写局部，弱化背景干扰",
)


def _split_into_clauses(text: str, max_chars: int) -> list[str]:
    sentences = [part for part in _SENTENCE_BOUNDARY.split(text) if part]
    clauses: list[str] = []
    for sentence in sentences:
        if len(sentence) <= max_chars:
            clauses.append(sentence)
            continue
        parts = [part for part in _CLAUSE_BOUNDARY.split(sentence) if part]
        clauses.extend(parts or [sentence])
    return clauses


def _pack_clauses(
    clauses: list[str],
    *,
    target_chars: int,
    min_chars: int,
    max_chars: int,
) -> list[str]:
    chunks: list[str] = []
    current = ""
    for clause in clauses:
        if not current:
            current = clause
            continue
        candidate = current + clause
        if len(candidate) <= target_chars or (
            len(current) < min_chars and len(candidate) <= max_chars
        ):
            current = candidate
        else:
            chunks.append(current)
            current = clause
    if current:
        chunks.append(current)

    normalized: list[str] = []
    for chunk in chunks:
        if len(chunk) <= max_chars:
            normalized.append(chunk)
            continue
        normalized.extend(_hard_split_chunk(chunk, target_chars))
    return _normalize_short_tail(normalized, min_chars, max_chars)


def _hard_split_chunk(text: str, max_chars: int) -> list[str]:
    chunks: list[str] = []
    while text:
        if len(text) <= max_chars:
            chunks.append(text)
            break
        cut = max_chars
        for index in range(max_chars - 1, max(0, max_chars - 8) - 1, -1):
            if text[index] in "，、：。！？；!?;":
                cut = index + 1
                break
        chunks.append(text[:cut])
        text = text[cut:]
    return [chunk for chunk in chunks if chunk]


def _normalize_short_tail(
    chunks: list[str], min_chars: int, max_chars: int
) -> list[str]:
    result = list(chunks)
    for _ in range(len(result) * 2 + 2):
        short_index = next(
            (index for index, chunk in enumerate(result) if len(chunk) < min_chars),
            None,
        )
        if short_index is None:
            return result

        index = short_index
        if index > 0 and len(result[index - 1]) + len(result[index]) <= max_chars:
            result[index - 1 : index + 1] = [
                result[index - 1] + result[index]
            ]
            continue
        if (
            index + 1 < len(result)
            and len(result[index]) + len(result[index + 1]) <= max_chars
        ):
            result[index : index + 2] = [result[index] + result[index + 1]]
            continue

        if index > 0:
            combined = result[index - 1] + result[index]
            split_at = max(min_chars, len(combined) // 2)
            if (
                min_chars <= split_at <= max_chars
                and min_chars <= len(combined) - split_at <= max_chars
            ):
                result[index - 1 : index + 1] = [
                    combined[:split_at],
                    combined[split_at:],
                ]
                continue

        if index + 1 < len(result):
            combined = result[index] + result[index + 1]
            split_at = max(min_chars, len(combined) // 2)
            if (
                min_chars <= split_at <= max_chars
                and min_chars <= len(combined) - split_at <= max_chars
            ):
                result[index : index + 2] = [
                    combined[:split_at],
                    combined[split_at:],
                ]
                continue

        if index > 0:
            result[index - 1 : index + 1] = [result[index - 1] + result[index]]
        elif index + 1 < len(result):
            result[index : index + 2] = [result[index] + result[index + 1]]
        else:
            break
    return result


def _split_narration(
    text: str,
    *,
    target_chars: int,
    min_chars: int,
    max_chars: int,
) -> list[str]:
    clauses = _split_into_clauses(text, max_chars)
    return _pack_clauses(
        clauses,
        target_chars=target_chars,
        min_chars=min_chars,
        max_chars=max_chars,
    )


def _visual_motifs(image_prompt: str) -> list[str]:
    motifs = [
        part.strip("，。；、： \n\t")
        for part in re.split(r"[，。；、：]", image_prompt)
        if part.strip("，。；、： \n\t")
    ]
    return motifs or [image_prompt]


def _build_image_prompt(
    chapter: Any,
    narration: str,
    global_index: int,
    total_shots: int,
    local_index: int,
) -> str:
    motifs = _visual_motifs(chapter.image_prompt)
    motif = motifs[(local_index - 1) % len(motifs)]
    composition = _COMPOSITIONS[(global_index - 1) % len(_COMPOSITIONS)]
    clean_narration = narration.strip("。！？；!?;，、： \n\t")
    return (
        f"本章世界设定：{chapter.image_prompt}。"
        f"当前镜头视觉重点：{motif}。"
        f"画面内容：{clean_narration}。"
        f"构图：{composition}。"
        f"第 {global_index}/{total_shots} 个分镜；"
        "主体、动作和构图必须与相邻分镜明显不同，"
        "保持同一世界观与美术风格，不出现文字。"
    )


def build_shots(script: Script, config: AppConfig) -> list[Shot]:
    min_chars = config.render.min_shot_narration_chars
    max_chars = config.render.max_shot_narration_chars
    target_chars = round(
        config.render.target_shot_duration
        * config.copy.estimated_cn_chars_per_second
    )
    target_chars = min(max(target_chars, min_chars), max_chars)

    chapter_chunks: list[tuple[Any, list[str]]] = []
    for chapter in script.chapters:
        if not chapter.narration:
            continue
        chapter_chunks.append(
            (
                chapter,
                _split_narration(
                    chapter.narration,
                    target_chars=target_chars,
                    min_chars=min_chars,
                    max_chars=max_chars,
                ),
            )
        )

    total_shots = sum(len(chunks) for _, chunks in chapter_chunks)
    shots: list[Shot] = []
    for chapter, chunks in chapter_chunks:
        for local_index, chunk in enumerate(chunks, start=1):
            if not chunk:
                break
            index = len(shots) + 1
            shots.append(
                Shot(
                    shot_id=f"shot_{index:03d}",
                    chapter_index=chapter.index,
                    index=index,
                    narration=chunk,
                    image_prompt=_build_image_prompt(
                        chapter,
                        chunk,
                        global_index=index,
                        total_shots=total_shots,
                        local_index=local_index,
                    ),
                    bgm_mood=chapter.bgm_mood,
                )
            )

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
