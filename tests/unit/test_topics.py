from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("life_copy")

from life_copy.topics import TopicParseResult, TopicParser


def test_reads_utf8_bom_and_ignores_comments_and_empty_lines(tmp_path: Path) -> None:
    path = tmp_path / "topics.txt"
    path.write_text(
        "\ufeff# 这是注释\n如果人生可以重来一次\n\n30 岁以后如何停止内耗\n\n那些在深夜改变命运的选择\n",
        encoding="utf-8-sig",
    )

    result = TopicParser().parse(path)

    assert result.valid == [
        "如果人生可以重来一次",
        "30 岁以后如何停止内耗",
        "那些在深夜改变命运的选择",
    ]
    assert result.invalid == []


def test_inline_hash_is_not_a_comment(tmp_path: Path) -> None:
    path = tmp_path / "topics.txt"
    path.write_text("人生副本 #3\n", encoding="utf-8")

    result = TopicParser().parse(path)

    assert result.valid == ["人生副本 #3"]


def test_preserves_input_order(tmp_path: Path) -> None:
    path = tmp_path / "topics.txt"
    path.write_text("第三\n第一\n第二\n", encoding="utf-8")

    result = TopicParser().parse(path)

    assert result.valid == ["第三", "第一", "第二"]


def test_empty_file_returns_empty_lists(tmp_path: Path) -> None:
    path = tmp_path / "topics.txt"
    path.write_text("", encoding="utf-8")

    result = TopicParser().parse(path)

    assert isinstance(result, TopicParseResult)
    assert result.valid == []
    assert result.invalid == []


def test_overlong_topic_is_marked_invalid(tmp_path: Path) -> None:
    path = tmp_path / "topics.txt"
    path.write_text("正常主题\n" + ("长" * 81) + "\n", encoding="utf-8")

    result = TopicParser(max_topic_chars=80).parse(path)

    assert result.valid == ["正常主题"]
    assert len(result.invalid) == 1
    assert result.invalid[0].reason == "too_long"


def test_default_topic_limit_is_500_chars(tmp_path: Path) -> None:
    path = tmp_path / "topics.txt"
    path.write_text("长" * 500 + "\n", encoding="utf-8")

    result = TopicParser().parse(path)

    assert result.valid == ["长" * 500]
    assert result.invalid == []
