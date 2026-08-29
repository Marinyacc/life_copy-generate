from __future__ import annotations

import pytest

pytest.importorskip("life_copy")

from life_copy.pipeline.runner import is_terminal_status, status_summary


@pytest.mark.parametrize("status", ["succeeded", "skipped"])
def test_terminal_statuses_are_recognized(status: str) -> None:
    assert is_terminal_status(status) is True


@pytest.mark.parametrize("status", ["pending", "running", "failed"])
def test_non_terminal_statuses_are_recognized(status: str) -> None:
    assert is_terminal_status(status) is False


def test_status_summary_counts_latest_records() -> None:
    records = [
        {"topic": "A", "status": "succeeded"},
        {"topic": "B", "status": "failed"},
        {"topic": "C", "status": "skipped"},
        {"topic": "D", "status": "running"},
    ]

    summary = status_summary(records)

    assert summary == {
        "total": 4,
        "succeeded": 1,
        "failed": 1,
        "skipped": 1,
        "running": 1,
        "pending": 0,
    }

