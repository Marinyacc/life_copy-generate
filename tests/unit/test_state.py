from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("life_copy")

from life_copy.pipeline.state import (
    append_manifest_record,
    latest_record_per_topic,
    read_manifest,
)


def _record(topic: str, status: str, updated_at: str) -> dict:
    return {
        "run_id": "20260829_001",
        "topic": topic,
        "slug": topic,
        "status": status,
        "stage": "copy",
        "updated_at": updated_at,
    }


def test_manifest_is_append_only_utf8_jsonl(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.jsonl"
    append_manifest_record(manifest, _record("主题", "pending", "2026-08-29T12:00:00Z"))
    append_manifest_record(manifest, _record("主题", "running", "2026-08-29T12:01:00Z"))

    records = read_manifest(manifest)

    assert len(records) == 2
    assert records[0]["topic"] == "主题"
    assert "\\u4e3b" not in manifest.read_text(encoding="utf-8")


def test_latest_record_per_topic_uses_last_snapshot() -> None:
    records = [
        _record("A", "running", "2026-08-29T12:00:00Z"),
        _record("B", "running", "2026-08-29T12:00:00Z"),
        _record("A", "succeeded", "2026-08-29T12:01:00Z"),
    ]

    latest = latest_record_per_topic(records)

    assert latest["A"]["status"] == "succeeded"
    assert latest["B"]["status"] == "running"


def test_manifest_can_be_loaded_as_json_lines(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text(
        json.dumps(_record("A", "succeeded", "2026-08-29T12:00:00Z"), ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )

    records = read_manifest(manifest)

    assert records[0]["status"] == "succeeded"

