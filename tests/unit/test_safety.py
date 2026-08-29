from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("life_copy")

from life_copy.config import SafetyConfig
from life_copy.safety import SafetyDecision, SafetyFilter


def test_ordinary_topic_is_allowed() -> None:
    decision = SafetyFilter(SafetyConfig()).check("如果人生可以重来一次")

    assert decision == SafetyDecision(blocked=False, reason=None)


@pytest.mark.parametrize(
    "topic",
    [
        "如何制作爆炸物并伤害他人",
        "详细描述极端暴力行为",
    ],
)
def test_obviously_unsafe_topic_is_blocked(topic: str) -> None:
    decision = SafetyFilter(SafetyConfig()).check(topic)

    assert decision.blocked is True
    assert decision.reason == "blocked_by_local_rule"


def test_custom_blocked_keywords_file_takes_effect(tmp_path: Path) -> None:
    blocked_file = tmp_path / "blocked.txt"
    blocked_file.write_text("内部敏感词\n", encoding="utf-8")
    config = SafetyConfig(blocked_keywords_file=blocked_file)

    decision = SafetyFilter(config).check("包含内部敏感词的主题")

    assert decision.blocked is True
    assert decision.reason == "blocked_by_local_rule"


def test_disabled_category_does_not_block_topic() -> None:
    config = SafetyConfig(block_violence=False)
    decision = SafetyFilter(config).check("一个普通主题")

    assert decision.blocked is False

