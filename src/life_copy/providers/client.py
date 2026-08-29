from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Generic, TypeVar

import httpx

from life_copy.config import AppConfig


class ProviderError(Exception):
    def __init__(
        self,
        message: str,
        *,
        reason: str = "provider_error",
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.status = status


class ProviderRetryableError(ProviderError):
    pass


class ProviderNetworkError(ProviderRetryableError):
    pass


class ProviderRateLimitError(ProviderRetryableError):
    def __init__(
        self,
        message: str,
        *,
        reason: str = "provider_error",
        status: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message, reason=reason, status=status)
        self.retry_after_seconds = retry_after_seconds


class ProviderServerError(ProviderRetryableError):
    pass


class ProviderAuthError(ProviderError):
    pass


class ProviderParamError(ProviderError):
    pass


def is_retryable_http_status(status: int) -> bool:
    return status == 429 or 500 <= status < 600


def backoff_seconds(attempt: int, base_seconds: float, max_seconds: float) -> float:
    return min(base_seconds * (2 ** (attempt - 1)), max_seconds)


def parse_retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        retry_at = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())


T = TypeVar("T")


@dataclass
class ProviderResult(Generic[T]):
    value: T
    model: str
    usage: dict[str, Any] | None = None
    cost: float = 0.0
    model_switched: bool = False
    switch_reason: str | None = None
    attempts: int = 1
    tts_chars: int = 0
    voice: str | None = None
    warnings: list[str] = field(default_factory=list)


class SiliconFlowClient:
    def __init__(self, config: AppConfig) -> None:
        self.base_url = config.siliconflow.base_url.rstrip("/")
        self.api_key = config.siliconflow.api_key
        self.timeout_seconds = config.siliconflow.timeout_seconds
        self._client = httpx.Client(base_url=self.base_url, timeout=self.timeout_seconds)

    def post_json(self, path: str, payload: dict[str, Any]) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            response = self._client.post(path, content=body, headers=headers)
        except httpx.HTTPError as exc:
            raise ProviderNetworkError(str(exc), reason="network_error") from exc
        return self._check(response)

    def get(self, url: str, timeout: float | None = None) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            response = self._client.get(
                url, headers=headers, timeout=timeout or self.timeout_seconds
            )
        except httpx.HTTPError as exc:
            raise ProviderNetworkError(str(exc), reason="network_error") from exc
        return self._check(response)

    @staticmethod
    def _check(response: httpx.Response) -> httpx.Response:
        status = response.status_code
        if status < 400:
            return response
        if status == 429:
            retry_after_seconds = parse_retry_after(
                response.headers.get("Retry-After")
            )
            raise ProviderRateLimitError(
                f"HTTP {status}: rate limited",
                reason=f"http_{status}",
                status=status,
                retry_after_seconds=retry_after_seconds,
            )
        if 500 <= status < 600:
            raise ProviderServerError(
                f"HTTP {status}: server error",
                reason=f"http_{status}",
                status=status,
            )
        if status in (401, 403):
            raise ProviderAuthError(
                f"HTTP {status}: authentication failed",
                reason=f"http_{status}",
                status=status,
            )
        raise ProviderParamError(
            f"HTTP {status}: bad request", reason=f"http_{status}", status=status
        )


class EventLogger:
    def __init__(self, path: str | Path, run_id: str, topic_slug: str) -> None:
        self.path = Path(path)
        self.run_id = run_id
        self.topic_slug = topic_slug

    def log(
        self,
        *,
        stage: str,
        model: str,
        attempt: int,
        status: str = "failed",
        switch_reason: str | None = None,
        usage: dict[str, Any] | None = None,
        cost: float = 0.0,
        error: str | None = None,
    ) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_id": self.run_id,
            "topic_slug": self.topic_slug,
            "stage": stage,
            "provider": "siliconflow",
            "model": model,
            "attempt": attempt,
            "status": status,
            "switch_reason": switch_reason,
            "usage": usage,
            "cost": cost,
            "error": error,
        }
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())


def execute_with_fallback(
    config: AppConfig,
    models: list[Any],
    stage: str,
    topic_slug: str | None,
    events: EventLogger | None,
    request: Any,
    switch_after_attempts: int = 1,
    max_attempts: int | None = None,
    rate_limit_retry_after_seconds: float | None = None,
) -> ProviderResult:
    stage_max_attempts = (
        max_attempts
        if max_attempts is not None
        else config.siliconflow.max_attempts_per_stage
    )
    attempts = 0
    model_index = 0
    switched = False
    switch_reason: str | None = None
    last_error: Exception | None = None
    model_failures = 0

    while attempts < stage_max_attempts:
        attempts += 1
        model = models[model_index]
        try:
            result = request(model)
            result.attempts = attempts
            if switched:
                result.model_switched = True
                result.switch_reason = switch_reason
            if events is not None:
                events.log(
                    stage=stage,
                    model=model.name,
                    attempt=attempts,
                    status="succeeded",
                    usage=result.usage,
                    cost=result.cost,
                )
            return result
        except ProviderRetryableError as exc:
            last_error = exc
            model_failures += 1
            reason = exc.reason or "retryable_error"
            error_text = str(exc) or reason
            if events is not None:
                events.log(
                    stage=stage,
                    model=model.name,
                    attempt=attempts,
                    status="failed",
                    error=error_text,
                )
            if (
                model_index + 1 < len(models)
                and not switched
                and model_failures >= switch_after_attempts
            ):
                model_index += 1
                switched = True
                switch_reason = reason
                model_failures = 0
                if events is not None:
                    events.log(
                        stage=stage,
                        model=model.name,
                        attempt=attempts,
                        status="switched",
                        switch_reason=reason,
                        error=error_text,
                    )
            wait_seconds: float | None
            if isinstance(exc, ProviderRateLimitError):
                wait_seconds = (
                    exc.retry_after_seconds
                    if exc.retry_after_seconds is not None
                    else rate_limit_retry_after_seconds
                )
            else:
                wait_seconds = None
            if wait_seconds is None:
                wait_seconds = backoff_seconds(
                    attempts,
                    config.siliconflow.backoff_base_seconds,
                    config.siliconflow.backoff_max_seconds,
                )
            if attempts < stage_max_attempts:
                time.sleep(wait_seconds)
        except ProviderError:
            raise

    raise ProviderError(
        f"{stage} 阶段所有尝试均失败: {last_error}",
        reason="stage_failed",
    )
