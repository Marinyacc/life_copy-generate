from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def append_manifest_record(manifest: str | Path, record: dict[str, Any]) -> None:
    path = Path(manifest)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_manifest(manifest: str | Path) -> list[dict[str, Any]]:
    path = Path(manifest)
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            records.append(json.loads(stripped))
    return records


def latest_record_per_topic(
    records: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for record in records:
        topic = record.get("topic", "")
        latest[topic] = record
    return latest
