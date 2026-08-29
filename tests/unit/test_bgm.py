from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("life_copy")

from life_copy.render.bgm import BgmLibrary, build_duck_filter, select_bgm


def test_bgm_library_indexes_mood_from_double_underscore(
    tmp_path: Path, sample_bgm: Path
) -> None:
    calm = tmp_path / "calm__night.mp3"
    tense = tmp_path / "tense__threshold.wav"
    calm.write_bytes(b"")
    tense.write_bytes(b"")

    library = BgmLibrary.from_dir(tmp_path)

    assert calm in library.moods["calm"]
    assert tense in library.moods["tense"]


def test_select_bgm_uses_requested_mood(tmp_path: Path) -> None:
    calm = tmp_path / "calm__night.mp3"
    calm.write_bytes(b"")
    library = BgmLibrary.from_dir(tmp_path)

    selected = select_bgm(library, mood="calm", index=0)

    assert selected == calm


def test_select_bgm_falls_back_to_global_list(tmp_path: Path) -> None:
    calm = tmp_path / "calm__night.mp3"
    calm.write_bytes(b"")
    library = BgmLibrary.from_dir(tmp_path)

    selected = select_bgm(library, mood="mysterious", index=0)

    assert selected == calm


def test_build_duck_filter_contains_sidechain_compressor() -> None:
    filter_graph = build_duck_filter(duck_level_db=-20)

    assert "sidechaincompress" in filter_graph
    assert "20" in filter_graph

