from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

from life_copy.config import ConfigurationError, load_config
from life_copy.pipeline.runner import (
    Runner,
    is_terminal_status,
    status_summary,
)
from life_copy.pipeline.state import read_manifest
from life_copy.topics import TopicParser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="life_copy")
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate", help="批量生成视频")
    generate.add_argument("topics", help="主题列表文件")
    generate.add_argument("--out", default=None, help="输出目录")
    generate.add_argument("--config", default="config.yaml", help="配置文件")

    resume = subparsers.add_parser("resume", help="恢复未完成的任务")
    resume.add_argument("--run-id", required=True)

    status = subparsers.add_parser("status", help="查看任务状态")
    status.add_argument("--run-id", required=True)
    return parser


def _run_generate(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    if args.out:
        config = config.model_copy(
            update={
                "app": config.app.model_copy(
                    update={"output_dir": Path(args.out)}
                )
            }
        )
    parsed = TopicParser().parse(args.topics)
    if not parsed.valid and not parsed.invalid:
        print("topics.txt 为空或没有有效主题")
        return 2
    runner = Runner(config)
    results = runner.run_batch(parsed.valid)
    for invalid in parsed.invalid:
        runner.record_skipped(invalid.text, invalid.reason)
    return 3 if any(result.status == "failed" for result in results) else 0


def _run_resume(args: argparse.Namespace) -> int:
    config = load_config()
    runner = Runner(config, run_id=args.run_id)
    records = read_manifest(runner.manifest_path)
    if not records:
        print(f"未找到运行记录: {args.run_id}")
        return 2
    latest = {}
    for record in records:
        latest[record["topic"]] = record
    results = []
    for topic, record in latest.items():
        if is_terminal_status(record["status"]):
            continue
        results.append(runner.run_topic(topic, append_running=True))
    return 3 if any(result.status == "failed" for result in results) else 0


def _run_status(args: argparse.Namespace) -> int:
    config = load_config(require_api_key=False)
    runner = Runner(config, run_id=args.run_id)
    records = read_manifest(runner.manifest_path)
    if not records:
        print(f"未找到运行记录: {args.run_id}")
        return 2
    latest = {}
    for record in records:
        latest[record["topic"]] = record
    for topic, record in latest.items():
        print(
            f"{topic}\t{record['status']}\t{record.get('stage', '')}\t"
            f"{record.get('attempts', 0)}\t{record.get('error') or ''}\t"
            f"{record.get('output_path') or ''}"
        )
    summary = status_summary(records)
    print(
        f"total={summary['total']} succeeded={summary['succeeded']} "
        f"failed={summary['failed']} skipped={summary['skipped']} "
        f"running={summary['running']} pending={summary['pending']}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "generate":
            return _run_generate(args)
        if args.command == "resume":
            return _run_resume(args)
        if args.command == "status":
            return _run_status(args)
    except ConfigurationError as exc:
        print(f"配置错误: {exc}")
        return 2
    except (OSError, ValueError) as exc:
        print(f"输入错误: {exc}")
        return 2
    except Exception:
        traceback.print_exc()
        return 1
    return 0
