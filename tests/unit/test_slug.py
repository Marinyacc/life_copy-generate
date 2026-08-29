from __future__ import annotations

import re

import pytest

pytest.importorskip("life_copy")

from life_copy.slug import slugify


def test_chinese_topic_stays_unchanged() -> None:
    assert slugify("如果人生可以重来一次") == "如果人生可以重来一次"


def test_mixed_topic_replaces_only_illegal_characters() -> None:
    assert slugify("30 岁以后如何停止内耗") == "30-岁以后如何停止内耗"


def test_consecutive_separators_are_collapsed() -> None:
    assert slugify("a / b \\ c") == "a-b-c"


def test_empty_slug_falls_back_to_video() -> None:
    assert slugify("!!!") == "video"


def test_long_slug_is_truncated_to_48_characters() -> None:
    assert len(slugify("好" * 80)) == 48


def test_duplicate_slug_gets_sha1_prefix() -> None:
    used = {"如果人生可以重来一次"}

    result = slugify("如果人生可以重来一次", used_slugs=used)

    assert result.startswith("如果人生可以重来一次-")
    assert re.fullmatch(r"如果人生可以重来一次-[0-9a-f]{8}", result)

