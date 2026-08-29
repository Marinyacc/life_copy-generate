from __future__ import annotations

import pytest

pytest.importorskip("life_copy")

import httpx

from life_copy.config import load_config
from life_copy.providers.client import (
    ProviderError,
    ProviderRateLimitError,
    SiliconFlowClient,
    backoff_seconds,
    execute_with_fallback,
    is_retryable_http_status,
    parse_retry_after,
)


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    return load_config()


class _Model:
    name = "Kwai-Kolors/Kolors"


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


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("12", 12.0),
        ("0", 0.0),
        ("", None),
        ("not-a-number", None),
        (None, None),
    ],
)
def test_parse_retry_after_handles_seconds_and_garbage(
    value: str | None, expected: float | None
) -> None:
    assert parse_retry_after(value) == expected


def test_rate_limit_error_carries_retry_after_header() -> None:
    response = httpx.Response(429, headers={"Retry-After": "17"})

    with pytest.raises(ProviderRateLimitError) as exc:
        SiliconFlowClient._check(response)

    assert exc.value.status == 429
    assert exc.value.retry_after_seconds == 17.0


def test_execute_with_fallback_uses_retry_after_for_image(
    config, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(
        "life_copy.providers.client.time.sleep",
        lambda seconds: sleeps.append(seconds),
    )
    calls: list[str] = []

    def request(model):
        calls.append(model.name)
        raise ProviderRateLimitError(
            "rate limited",
            reason="http_429",
            status=429,
            retry_after_seconds=1.25,
        )

    with pytest.raises(ProviderError):
        execute_with_fallback(
            config,
            [_Model()],
            "image",
            None,
            None,
            request,
            max_attempts=2,
            rate_limit_retry_after_seconds=99.0,
        )

    assert calls == [_Model.name, _Model.name]
    assert sleeps == [1.25]


def test_execute_with_fallback_uses_configured_retry_after_when_missing(
    config, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(
        "life_copy.providers.client.time.sleep",
        lambda seconds: sleeps.append(seconds),
    )

    def request(model):
        raise ProviderRateLimitError(
            "rate limited",
            reason="http_429",
            status=429,
        )

    with pytest.raises(ProviderError):
        execute_with_fallback(
            config,
            [_Model()],
            "image",
            None,
            None,
            request,
            max_attempts=2,
            rate_limit_retry_after_seconds=2.5,
        )

    assert sleeps == [2.5]
