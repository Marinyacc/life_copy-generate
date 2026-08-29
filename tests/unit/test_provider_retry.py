from __future__ import annotations

import pytest

pytest.importorskip("life_copy")

from life_copy.providers.client import (
    backoff_seconds,
    is_retryable_http_status,
)


@pytest.mark.parametrize(
    ("attempt", "expected"),
    [
        (1, 1.0),
        (2, 2.0),
        (3, 4.0),
        (4, 8.0),
    ],
)
def test_exponential_backoff_uses_attempt_index(
    attempt: int, expected: float
) -> None:
    assert backoff_seconds(
        attempt,
        base_seconds=1.0,
        max_seconds=30.0,
    ) == expected


def test_backoff_is_capped_at_maximum() -> None:
    assert backoff_seconds(20, base_seconds=1.0, max_seconds=30.0) == 30.0


@pytest.mark.parametrize("status", [429, 500, 502, 503])
def test_retryable_http_statuses(status: int) -> None:
    assert is_retryable_http_status(status) is True


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_non_retryable_http_statuses(status: int) -> None:
    assert is_retryable_http_status(status) is False

