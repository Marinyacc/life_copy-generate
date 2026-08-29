from __future__ import annotations

import pytest

pytest.importorskip("life_copy")

from life_copy.pipeline.cost import CostLimitExceeded, CostTracker, check_tts_chars


def test_cost_tracker_accumulates_copy_tokens() -> None:
    tracker = CostTracker()

    tracker.record_copy(input_tokens=120, output_tokens=380)
    tracker.record_copy(input_tokens=100, output_tokens=200)

    assert tracker.copy_tokens == 800


def test_cost_tracker_accumulates_images_and_tts_chars() -> None:
    tracker = CostTracker()

    tracker.record_image(count=2)
    tracker.record_tts(chars=1500)

    assert tracker.image_count == 2
    assert tracker.tts_chars == 1500


def test_tts_chars_within_limit_passes() -> None:
    assert check_tts_chars(total_chars=100, max_chars=200) is None


def test_tts_chars_over_limit_raises_with_structured_reason() -> None:
    with pytest.raises(CostLimitExceeded) as exc_info:
        check_tts_chars(total_chars=21000, max_chars=20000)

    assert exc_info.value.reason == "cost_limit_exceeded"
    assert exc_info.value.limit == "max_tts_chars"
    assert exc_info.value.actual == 21000
    assert exc_info.value.allowed == 20000

