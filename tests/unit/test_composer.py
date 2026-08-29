from __future__ import annotations

import pytest

pytest.importorskip("life_copy")

from life_copy.render.composer import build_filtergraph


def test_filtergraph_contains_camera_transition_subtitles_and_ducking() -> None:
    graph = build_filtergraph(
        scene_count=3,
        width=1920,
        height=1080,
        fps=30,
        transition_duration=0.4,
        subtitle_path="subtitles.ass",
    )

    assert "zoompan" in graph
    assert "scale=2880:1620" in graph
    assert "xfade" in graph
    assert "subtitles" in graph
    assert "sidechaincompress" in graph
