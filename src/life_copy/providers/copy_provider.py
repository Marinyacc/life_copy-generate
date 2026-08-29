from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from life_copy.config import AppConfig
from life_copy.models import Chapter, Script
from life_copy.providers.client import (
    EventLogger,
    ProviderResult,
    ProviderRetryableError,
    SiliconFlowClient,
    execute_with_fallback,
)
from life_copy.slug import slugify


class ScriptParseError(Exception):
    pass


@dataclass
class ValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)


KNOWN_MOODS = {"calm", "tense", "mysterious", "uplifting", "sad", "warm", "epic"}


def extract_script_json(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("{"):
        return json.loads(text)
    match = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if match:
        return json.loads(match.group(1).strip())
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return json.loads(text[start : end + 1])
    raise ScriptParseError("响应中未找到可解析的 JSON")


def extract_script_payload(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise ScriptParseError("响应不是 JSON 对象")
    if "choices" in body:
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ScriptParseError("choices 响应结构不完整") from exc
        return extract_script_json(content)
    if any(key in body for key in ("title", "chapters", "video_id")):
        return body
    raise ScriptParseError("响应缺少脚本字段")


def normalize_script(
    script: Script,
    video_id: str,
    required_tag: str = "人生副本",
) -> Script:
    chapters = sorted(script.chapters, key=lambda chapter: chapter.index)
    normalized: list[Chapter] = []
    for index, chapter in enumerate(chapters, start=1):
        mood = chapter.bgm_mood if chapter.bgm_mood in KNOWN_MOODS else "calm"
        normalized.append(
            Chapter(
                index=index,
                heading=chapter.heading,
                narration=chapter.narration,
                image_prompt=chapter.image_prompt,
                bgm_mood=mood,
            )
        )
    return script.model_copy(
        update={
            "video_id": video_id,
            "chapters": normalized,
            "tags": _with_required_tag(script.tags, required_tag),
        }
    )


def _with_required_tag(tags: list[str], required_tag: str) -> list[str]:
    if required_tag in tags:
        return tags
    return [*tags, required_tag]


def validate_script(script: Script, config: AppConfig) -> ValidationResult:
    errors: list[str] = []
    if not (
        config.copy.min_title_chars
        <= len(script.title)
        <= config.copy.max_title_chars
    ):
        errors.append(
            f"标题长度 {len(script.title)} 超出 "
            f"{config.copy.min_title_chars}-{config.copy.max_title_chars}"
        )
    if not (
        config.copy.min_hook_chars
        <= len(script.hook)
        <= config.copy.max_hook_chars
    ):
        errors.append(
            f"hook 长度 {len(script.hook)} 超出 "
            f"{config.copy.min_hook_chars}-{config.copy.max_hook_chars}"
        )
    if not (
        config.copy.min_ending_chars
        <= len(script.ending)
        <= config.copy.max_ending_chars
    ):
        errors.append(
            f"ending 长度 {len(script.ending)} 超出 "
            f"{config.copy.min_ending_chars}-{config.copy.max_ending_chars}"
        )
    if config.copy.required_tag not in script.tags:
        errors.append(f"tags 缺少必需标签 {config.copy.required_tag}")
    chapter_count = len(script.chapters)
    if not (
        config.copy.min_chapters
        <= chapter_count
        <= config.copy.max_chapters
    ):
        errors.append(
            f"章节数 {chapter_count} 超出 "
            f"{config.copy.min_chapters}-{config.copy.max_chapters}"
        )
    for chapter in script.chapters:
        length = len(chapter.narration)
        if not (
            config.copy.min_narration_chars
            <= length
            <= config.copy.max_narration_chars
        ):
            errors.append(
                f"第 {chapter.index} 章 narration 长度 {length} "
                f"超出 {config.copy.min_narration_chars}-{config.copy.max_narration_chars}"
            )
        if not (
            config.copy.min_heading_chars
            <= len(chapter.heading)
            <= config.copy.max_heading_chars
        ):
            errors.append(
                f"第 {chapter.index} 章 heading 长度 {len(chapter.heading)} "
                f"超出 {config.copy.min_heading_chars}-{config.copy.max_heading_chars}"
            )
        if not chapter.image_prompt.strip():
            errors.append(f"第 {chapter.index} 章 image_prompt 为空")
        elif not (
            config.copy.min_image_prompt_chars
            <= len(chapter.image_prompt)
            <= config.copy.max_image_prompt_chars
        ):
            errors.append(
                f"第 {chapter.index} 章 image_prompt 长度 "
                f"{len(chapter.image_prompt)} 超出 "
                f"{config.copy.min_image_prompt_chars}-"
                f"{config.copy.max_image_prompt_chars}"
            )
    narration_chars = (
        len(script.hook)
        + sum(len(chapter.narration) for chapter in script.chapters)
        + len(script.ending)
    )
    if not (
        config.copy.min_script_chars
        <= narration_chars
        <= config.copy.max_script_chars
    ):
        errors.append(
            f"总旁白长度 {narration_chars} 超出 "
            f"{config.copy.min_script_chars}-{config.copy.max_script_chars}"
        )
    duration = estimate_duration_seconds(script, config)
    if not (
        config.copy.min_duration_seconds
        <= duration
        <= config.copy.max_duration_seconds
    ):
        errors.append(
            f"预计时长 {duration:.1f}s 超出 "
            f"{config.copy.min_duration_seconds}-{config.copy.max_duration_seconds}s"
        )
    return ValidationResult(valid=not errors, errors=errors)


def estimate_duration_seconds(script: Script, config: AppConfig) -> float:
    narration_chars = (
        len(script.hook)
        + sum(len(chapter.narration) for chapter in script.chapters)
        + len(script.ending)
    )
    speech_seconds = narration_chars / config.copy.estimated_cn_chars_per_second
    return (
        speech_seconds
        + config.render.intro_duration
        + config.render.ending_duration
    )


def _system_prompt() -> str:
    return (
        "你是一名中文视频脚本策划，输出简体中文。\n"
        "文案结构必须符合“进入人生副本 -> 3-5 个章节 -> 副本结算/金句”。\n"
        "每章旁白适合沉稳男声朗读，避免口语化填充词。\n"
        "每章图片提示词用于生成本章统一风格的概念插画，不固定人物外观。\n"
        "输出只包含 JSON，不输出 Markdown 说明。"
    )


def _user_prompt(topic: str) -> str:
    return f"""主题：{topic}

请生成《人生副本》脚本，要求：
1. 开场 hook 独立成段，建立“进入副本”的沉浸感。
2. 章节数量为 3-5 章。
3. 每章包含 heading、narration、image_prompt、bgm_mood。
4. 结尾金句独立成段，完成“副本结算”。
5. 全片旁白预计 5-8 分钟，中文普通话朗读。

返回以下 JSON 结构：
{{
  "video_id": "<安全 slug>",
  "title": "...",
  "hook": "...",
  "chapters": [
    {{
      "index": 1,
      "heading": "...",
      "narration": "...",
      "image_prompt": "...",
      "bgm_mood": "calm"
    }}
  ],
  "ending": "...",
  "tags": ["人生副本"]
}}"""


class CopyProvider:
    stage = "copy"

    def __init__(
        self,
        config: AppConfig,
        events: EventLogger | None = None,
    ) -> None:
        self.config = config
        self.client = SiliconFlowClient(config)
        self.events = events

    def generate(self, topic: str) -> ProviderResult[Script]:
        topic_slug = slugify(topic)

        def request(model: Any) -> ProviderResult[Script]:
            payload = {
                "model": model.name,
                "messages": [
                    {"role": "system", "content": _system_prompt()},
                    {"role": "user", "content": _user_prompt(topic)},
                ],
                "max_tokens": self.config.copy.max_output_tokens,
                "temperature": self.config.copy.temperature,
            }
            response = self.client.post_json("/chat/completions", payload)
            body = response.json()
            try:
                raw = extract_script_payload(body)
                script = Script.model_validate(raw)
            except (ScriptParseError, ValueError) as exc:
                raise ProviderRetryableError(
                    f"脚本解析失败: {exc}", reason="invalid_json"
                ) from exc
            script = normalize_script(
                script,
                topic_slug,
                self.config.copy.required_tag,
            )
            validation = validate_script(script, self.config)
            if not validation.valid:
                raise ProviderRetryableError(
                    "脚本校验失败: " + "; ".join(validation.errors),
                    reason="script_validation_failed",
                )
            usage = body.get("usage") if isinstance(body, dict) else None
            cost = 0.0
            if isinstance(usage, dict):
                input_tokens = int(usage.get("prompt_tokens", 0) or 0)
                output_tokens = int(usage.get("completion_tokens", 0) or 0)
                cost = (
                    input_tokens * model.cost_per_input_token
                    + output_tokens * model.cost_per_output_token
                )
            return ProviderResult(
                value=script,
                model=model.name,
                usage=usage,
                cost=cost,
            )

        return execute_with_fallback(
            self.config,
            self.config.copy.models,
            self.stage,
            topic_slug,
            self.events,
            request,
        )
