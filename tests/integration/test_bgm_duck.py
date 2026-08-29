from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("life_copy")

from life_copy.render.bgm import BgmLibrary, build_duck_filter, select_bgm
from life_copy.render.ffmpeg import duck_background_music


def test_bgm_ducking_command_uses_sidechaincompressor(
    tmp_path: Path, sample_bgm: Path, sample_wav: Path
) -> None:
    bgm_dir = tmp_path / "bgm"
    bgm_dir.mkdir()
    calm = bgm_dir / "calm__sample.wav"
    calm.write_bytes(sample_bgm.read_bytes())
    library = BgmLibrary.from_dir(bgm_dir)
    selected = select_bgm(library, mood="calm", index=0)

    output = duck_background_music(
        bgm_path=selected,
        narration_path=sample_wav,
        output_path=tmp_path / "ducked.wav",
        duck_level_db=-20,
    )

    assert output.exists()
    assert "sidechaincompress" in build_duck_filter(duck_level_db=-20)


def test_no_matching_mood_falls_back_to_global_bgm(tmp_path: Path) -> None:
    bgm_dir = tmp_path / "bgm"
    bgm_dir.mkdir()
    calm = bgm_dir / "calm__sample.wav"
    calm.write_bytes(b"")
    library = BgmLibrary.from_dir(bgm_dir)

    selected = select_bgm(library, mood="epic", index=0)

    assert selected == calm

