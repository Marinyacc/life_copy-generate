from __future__ import annotations

import pytest

pytest.importorskip("life_copy")

from life_copy.cli import build_parser


def test_generate_command_parses_positional_and_options() -> None:
    parser = build_parser()

    args = parser.parse_args(
        ["generate", "topics.txt", "--out", "output", "--config", "config.yaml"]
    )

    assert args.command == "generate"
    assert args.topics == "topics.txt"
    assert args.out == "output"
    assert args.config == "config.yaml"


def test_resume_command_requires_run_id() -> None:
    parser = build_parser()

    args = parser.parse_args(["resume", "--run-id", "20260829_001"])

    assert args.command == "resume"
    assert args.run_id == "20260829_001"


def test_status_command_parses_run_id() -> None:
    parser = build_parser()

    args = parser.parse_args(["status", "--run-id", "20260829_001"])

    assert args.command == "status"
    assert args.run_id == "20260829_001"

