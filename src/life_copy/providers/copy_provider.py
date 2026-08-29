from __future__ import annotations

import json
import math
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
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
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


def _target_narration_length(script: Script, config: AppConfig) -> int:
    fixed_chars = len(script.hook) + len(script.ending)
    target_total = config.copy.min_script_chars + 120
    per_chapter = math.ceil(max(1, target_total - fixed_chars) / len(script.chapters))
    return min(
        config.copy.max_narration_chars - 10,
        max(config.copy.min_narration_chars, per_chapter),
    )


def _chat_content(body: Any) -> str:
    if not isinstance(body, dict):
        raise ScriptParseError("响应不是 JSON 对象")
    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ScriptParseError("choices 响应结构不完整") from exc
    if not isinstance(content, str) or not content.strip():
        raise ScriptParseError("响应内容为空")
    return content.strip()


def _expansion_prompt(narration: str, target_chars: int) -> str:
    return (
        f"请把下面这段旁白扩写到 {target_chars} 字左右，"
        "保持沉稳男声朗读风格，补充场景细节、内心独白和情绪推进。"
        "不要输出标题、解释、Markdown、引号或任何前后缀，只输出旁白正文。\n\n"
        f"{narration}"
    )


def _system_prompt() -> str:
    return (
        "你是一名中文视频脚本策划，输出简体中文。\n"
        "文案结构必须符合“进入人生副本 -> 3-5 个章节 -> 副本结算/金句”。\n"
        "每章旁白适合沉稳男声朗读，避免口语化填充词。\n"
        "每章图片提示词用于生成本章统一风格的概念插画，"
        "必须包含 2-3 个可切换的视觉焦点，不固定人物外观。\n"
        "输出只包含 JSON，不输出 Markdown 说明。"
    )


def _user_prompt(
    topic: str,
    config: AppConfig,
    feedback: str | None = None,
) -> str:
    c = config.copy
    feedback_block = ""
    if feedback:
        feedback_block = (
            "\n上一轮生成未通过，请修复后只返回一个合法 JSON 对象：\n"
            f"{feedback}\n"
        )
    return f"""主题：{topic}

请生成《人生副本》脚本，要求：
1. 开场 hook 独立成段，建立“进入副本”的沉浸感。
2. 章节数量为 3-5 章。
3. 每章包含 heading、narration、image_prompt、bgm_mood。
4. 结尾金句独立成段，完成“副本结算”。
5. 中文字数严格按以下范围控制（按 Unicode 字符数计算）：
   - hook：{c.min_hook_chars}-{c.max_hook_chars} 字
   - 每章 narration：{c.min_narration_chars}-{c.max_narration_chars} 字
   - 每章 image_prompt：{c.min_image_prompt_chars}-{c.max_image_prompt_chars} 字，
     包含具体场景、主体、背景和至少 2 个可切换的视觉焦点
   - ending：{c.min_ending_chars}-{c.max_ending_chars} 字
   - hook + 所有 narration + ending 总计：{c.min_script_chars}-{c.max_script_chars} 字
   - 预计总时长：{c.min_duration_seconds}-{c.max_duration_seconds} 秒
6. 中文普通话朗读，旁白适合沉稳男声，避免口语化填充词。
7. 只返回一个合法 JSON 对象；属性名和字符串必须使用双引号，不要 Markdown 代码块、注释、尾逗号或 JSON 之外的解释。
{feedback_block}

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
        feedback: str | None = None

        def request(model: Any) -> ProviderResult[Script]:
            nonlocal feedback
            payload = {
                "model": model.name,
                "messages": [
                    {"role": "system", "content": _system_prompt()},
                    {"role": "user", "content": _user_prompt(topic, self.config, feedback)},
                ],
                "max_tokens": self.config.copy.max_output_tokens,
                "temperature": self.config.copy.temperature,
            }
            if model.json_mode:
                payload["response_format"] = {"type": "json_object"}
            response = self.client.post_json("/chat/completions", payload)
            body = response.json()
            try:
                raw = extract_script_payload(body)
                script = Script.model_validate(raw)
            except (ScriptParseError, ValueError) as exc:
                feedback = (
                    "上一轮响应无法解析为合法 JSON。"
                    "请只返回一个 JSON 对象，属性名和字符串使用双引号，"
                    "不要输出 Markdown、注释或多余文字。"
                )
                raise ProviderRetryableError(
                    f"脚本解析失败: {exc}", reason="invalid_json"
                ) from exc
            script = normalize_script(
                script,
                topic_slug,
                self.config.copy.required_tag,
            )
            script = self._expand_short_script(script, model)
            validation = validate_script(script, self.config)
            if not validation.valid:
                feedback = "上一轮脚本校验失败：\n" + "\n".join(
                    f"- {error}" for error in validation.errors
                )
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
            switch_after_attempts=2,
        )

    def _expand_short_script(self, script: Script, model: Any) -> Script:
        if not script.chapters:
            return script
        lengths = [len(chapter.narration) for chapter in script.chapters]
        total_narration_chars = (
            len(script.hook) + sum(lengths) + len(script.ending)
        )
        if (
            total_narration_chars >= self.config.copy.min_script_chars
            and all(
                length >= self.config.copy.min_narration_chars
                for length in lengths
            )
        ):
            return script

        target = _target_narration_length(script, self.config)
        expanded: list[Chapter] = []
        for chapter in script.chapters:
            if len(chapter.narration) >= target:
                expanded.append(chapter)
                continue
            response = self.client.post_json(
                "/chat/completions",
                {
                    "model": model.name,
                    "messages": [
                        {
                            "role": "system",
                            "content": "你是中文视频脚本编辑，只输出旁白正文。",
                        },
                        {
                            "role": "user",
                            "content": _expansion_prompt(
                                chapter.narration, target
                            ),
                        },
                    ],
                    "max_tokens": 1024,
                    "temperature": 0.6,
                },
            )
            try:
                narration = _chat_content(response.json())
            except ScriptParseError as exc:
                raise ProviderRetryableError(
                    f"章节扩写响应解析失败: {exc}",
                    reason="chapter_expansion_invalid",
                ) from exc
            narration = re.sub(
                r"^(旁白|文案)\s*[:：]\s*", "", narration
            ).strip()
            if len(narration) > self.config.copy.max_narration_chars:
                narration = narration[: self.config.copy.max_narration_chars]
            expanded.append(
                chapter.model_copy(update={"narration": narration})
            )
        return script.model_copy(update={"chapters": expanded})
