from __future__ import annotations

from dataclasses import dataclass, field


class CostLimitExceeded(Exception):
    def __init__(
        self,
        reason: str,
        limit: str,
        actual: float | int,
        allowed: float | int,
    ) -> None:
        super().__init__(
            f"{reason}: {limit} 实际 {actual} 超过上限 {allowed}"
        )
        self.reason = reason
        self.limit = limit
        self.actual = actual
        self.allowed = allowed


@dataclass
class CostTracker:
    copy_tokens: int = 0
    image_count: int = 0
    tts_chars: int = 0
    estimated_cost: float = 0.0

    def record_copy(self, input_tokens: int, output_tokens: int) -> None:
        self.copy_tokens += input_tokens + output_tokens

    def record_image(self, count: int) -> None:
        self.image_count += count

    def record_tts(self, chars: int) -> None:
        self.tts_chars += chars

    def add_cost(self, amount: float) -> None:
        self.estimated_cost += amount

    def summary(self) -> dict[str, float | int]:
        return {
            "copy_tokens": self.copy_tokens,
            "image_count": self.image_count,
            "tts_chars": self.tts_chars,
            "estimated_cost": round(self.estimated_cost, 6),
        }


def check_tts_chars(total_chars: int, max_chars: int) -> None:
    if total_chars > max_chars:
        raise CostLimitExceeded(
            "cost_limit_exceeded",
            "max_tts_chars",
            total_chars,
            max_chars,
        )


def check_copy_tokens(total_tokens: int, max_tokens: int) -> None:
    if total_tokens > max_tokens:
        raise CostLimitExceeded(
            "cost_limit_exceeded",
            "max_copy_tokens",
            total_tokens,
            max_tokens,
        )
