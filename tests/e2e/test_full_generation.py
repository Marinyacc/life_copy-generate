from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("life_copy")

from life_copy.cli import main


@pytest.mark.e2e
def test_full_generation_requires_real_api_key(tmp_path: Path) -> None:
    topics = Path(__file__).parent.parent / "fixtures" / "topics" / "e2e_three_topics.txt"
    output = tmp_path / "output"

    exit_code = main(
        [
            "generate",
            str(topics),
            "--out",
            str(output),
            "--config",
            str(Path(__file__).parent.parent.parent / "config.example.yaml"),
        ]
    )

    assert exit_code == 0
    mp4_files = list(output.rglob("*.mp4"))
    srt_files = list(output.rglob("*.srt"))
    assert len(mp4_files) == 3
    assert len(srt_files) == 3
    assert not list(output.rglob("*.jpg"))
    assert not list(output.rglob("*.wav"))

