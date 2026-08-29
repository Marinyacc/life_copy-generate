from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx

pytest.importorskip("life_copy")

from life_copy.cli import main
from life_copy.config import load_config


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    loaded = load_config()
    return loaded.model_copy(
        update={
            "app": loaded.app.model_copy(
                update={
                    "output_dir": tmp_path / "output",
                    "runs_dir": tmp_path / ".runs",
                }
            )
        }
    )


def test_all_provider_models_fail_and_batch_continues(
    config,
    valid_script_dict: dict,
    tmp_path: Path,
) -> None:
    base_url = config.siliconflow.base_url
    topics_file = tmp_path / "topics.txt"
    topics_file.write_text("第一主题\n第二主题\n", encoding="utf-8")
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "app:\n"
        f"  output_dir: {config.app.output_dir.as_posix()}\n"
        f"  runs_dir: {config.app.runs_dir.as_posix()}\n",
        encoding="utf-8",
    )

    with respx.mock as mock:
        mock.post(f"{base_url}/chat/completions").mock(
            return_value=httpx.Response(500, json={"error": {"message": "boom"}})
        )

        exit_code = main(
            ["generate", str(topics_file), "--config", str(config_path)]
        )

    assert exit_code == 3
    manifest = next(config.app.runs_dir.glob("*/manifest.jsonl"))
    lines = manifest.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) >= 4
    assert '"status": "failed"' in lines[-2]
    assert '"stage": "copy"' in lines[-2]
    assert '"error"' in lines[-2]
    assert "第二主题" in lines[-1]
