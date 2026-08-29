from __future__ import annotations

from pydantic import BaseModel


class Chapter(BaseModel):
    index: int
    heading: str
    narration: str
    image_prompt: str
    bgm_mood: str


class Script(BaseModel):
    video_id: str
    title: str
    hook: str
    chapters: list[Chapter]
    ending: str
    tags: list[str]
