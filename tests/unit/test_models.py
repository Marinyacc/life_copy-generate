from __future__ import annotations

import json

import pytest

pytest.importorskip("life_copy")

from life_copy.models import Chapter, Script


def test_script_model_parses_minimal_json() -> None:
    payload = {
        "video_id": "safe-slug",
        "title": "标题",
        "hook": "开场白",
        "chapters": [
            {
                "index": 1,
                "heading": "章节",
                "narration": "旁白",
                "image_prompt": "画面",
                "bgm_mood": "calm",
            }
        ],
        "ending": "结尾",
        "tags": ["人生副本"],
    }

    script = Script.model_validate(payload)

    assert isinstance(script.chapters[0], Chapter)
    assert script.video_id == "safe-slug"


def test_script_model_keeps_chapter_order_from_json(valid_script_dict: dict) -> None:
    script = Script.model_validate_json(json.dumps(valid_script_dict, ensure_ascii=False))

    assert [chapter.index for chapter in script.chapters] == [1, 2, 3]

