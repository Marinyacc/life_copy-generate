from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from life_copy.config import AppConfig
from life_copy.models import Script
from life_copy.pipeline.cost import (
    CostLimitExceeded,
    CostTracker,
    check_copy_tokens,
    check_tts_chars,
)
from life_copy.pipeline.state import (
    append_manifest_record,
    latest_record_per_topic,
    read_manifest,
)
from life_copy.providers.client import EventLogger, ProviderError
from life_copy.providers.copy_provider import CopyProvider
from life_copy.providers.image_provider import ImageProvider
from life_copy.providers.tts_provider import TTSProvider
from life_copy.render.bgm import BgmLibrary, select_bgm
from life_copy.render.composer import _mix_audio_labels, compose
from life_copy.render.ffmpeg import (
    RenderError,
    find_ffmpeg_exe,
    probe_audio_duration,
    probe_media,
    run_ffmpeg,
)
from life_copy.render.shot_planner import Shot, build_shots
from life_copy.render.timeline import Timeline, build_timeline
from life_copy.safety import SafetyFilter
from life_copy.slug import slugify


TERMINAL_STATUSES = {"succeeded", "skipped"}


def is_terminal_status(status: str) -> bool:
    return status in TERMINAL_STATUSES


def status_summary(records: list[dict[str, object]]) -> dict[str, int]:
    latest = latest_record_per_topic(records)
    counts: Counter[str] = Counter()
    for record in latest.values():
        counts[record.get("status", "pending")] += 1
    return {
        "total": len(latest),
        "succeeded": counts.get("succeeded", 0),
        "failed": counts.get("failed", 0),
        "skipped": counts.get("skipped", 0),
        "running": counts.get("running", 0),
        "pending": counts.get("pending", 0),
    }


def next_run_id(runs_dir: str | Path, explicit: str | None = None) -> str:
    if explicit:
        return explicit
    root = Path(runs_dir)
    today = date.today().strftime("%Y%m%d")
    max_sequence = 0
    if root.exists():
        for entry in root.iterdir():
            if not entry.is_dir():
                continue
            name = entry.name
            if name.startswith(today + "_"):
                try:
                    sequence = int(name.rsplit("_", 1)[1])
                    max_sequence = max(max_sequence, sequence)
                except (ValueError, IndexError):
                    continue
    return f"{today}_{max_sequence + 1:03d}"


@dataclass
class TaskResult:
    status: str
    slug: str
    stage: str
    error: str | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Runner:
    def __init__(
        self,
        config: AppConfig,
        run_id: str | None = None,
    ) -> None:
        self.config = config
        self.run_id = run_id or next_run_id(
            config.app.runs_dir, config.app.run_id
        )
        self.run_dir = Path(config.app.runs_dir) / self.run_id
        self.manifest_path = self.run_dir / "manifest.jsonl"
        self.events_path = self.run_dir / "provider_events.jsonl"
        self.used_slugs: set[str] = set()

    def _base_record(
        self, topic: str, slug: str, **overrides: object
    ) -> dict[str, object]:
        record: dict[str, object] = {
            "run_id": self.run_id,
            "topic": topic,
            "slug": slug,
            "status": "pending",
            "stage": "copy",
            "output_path": None,
            "attempts": 0,
            "error": None,
            "updated_at": _now(),
            "started_at": None,
            "finished_at": None,
            "artifacts": {},
            "cost": {
                "copy_tokens": 0,
                "image_count": 0,
                "tts_chars": 0,
                "estimated_cost": 0.0,
            },
            "warnings": [],
        }
        record.update(overrides)
        return record

    def _append(self, record: dict[str, object]) -> None:
        append_manifest_record(self.manifest_path, record)

    def record_skipped(self, topic: str, reason: str) -> TaskResult:
        slug = slugify(topic, used_slugs=self.used_slugs)
        self._append(
            self._base_record(
                topic,
                slug,
                status="skipped",
                stage="copy",
                attempts=1,
                error=reason,
                finished_at=_now(),
            )
        )
        return TaskResult("skipped", slug, "copy", reason)

    def run_batch(self, topics: list[str]) -> list[TaskResult]:
        self.run_dir.mkdir(parents=True, exist_ok=True)
        for topic in topics:
            slug = slugify(topic, used_slugs=self.used_slugs)
            self._append(self._base_record(topic, slug))
        results: list[TaskResult] = []
        for topic in topics:
            results.append(self.run_topic(topic))
        return results

    def run_topic(
        self, topic: str, *, append_running: bool = False
    ) -> TaskResult:
        slug = slugify(topic, used_slugs=self.used_slugs)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        decision = SafetyFilter(self.config.safety).check(topic)
        if decision.blocked:
            return self.record_skipped(
                topic, decision.reason or "blocked_by_local_rule"
            )
        started = _now()
        if append_running:
            self._append(
                self._base_record(
                    topic,
                    slug,
                    status="running",
                    stage="copy",
                    attempts=1,
                    started_at=started,
                )
            )
        work = self.run_dir / "work" / slug
        logger = EventLogger(self.events_path, self.run_id, slug)
        tracker = CostTracker()
        stage = "copy"
        output_path = (
            Path(self.config.app.output_dir) / slug / f"{slug}.mp4"
        )
        try:
            script, shots = self._copy_stage(
                topic, slug, work, tracker, logger
            )
            stage = "image"
            self._image_stage(shots, work, tracker, logger)
            stage = "tts"
            durations = self._tts_stage(
                script, shots, work, tracker, logger
            )
            stage = "render"
            self._render_stage(
                script, shots, durations, work, slug, output_path
            )
            artifacts = {
                "script": str(work / "script.json"),
                "shots": str(work / "shots.json"),
                "images": [
                    str(work / "images" / f"shot_{shot.index:03d}.jpg")
                    for shot in shots
                ],
                "audio": [
                    str(
                        work
                        / "audio"
                        / f"narration_shot_{shot.index:03d}.wav"
                    )
                    for shot in shots
                ],
            }
            self._append(
                self._base_record(
                    topic,
                    slug,
                    status="succeeded",
                    stage="render",
                    attempts=1,
                    output_path=str(output_path),
                    started_at=started,
                    finished_at=_now(),
                    artifacts=artifacts,
                    cost=tracker.summary(),
                )
            )
            if self.config.app.cleanup_intermediates:
                shutil.rmtree(work, ignore_errors=True)
            return TaskResult("succeeded", slug, "render")
        except CostLimitExceeded as exc:
            error = str(exc)
        except (ProviderError, RenderError) as exc:
            error = str(exc) or getattr(exc, "reason", "stage_failed")
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        self._append(
            self._base_record(
                topic,
                slug,
                status="failed",
                stage=stage,
                attempts=1,
                error=error,
                started_at=started,
                finished_at=_now(),
                cost=tracker.summary(),
            )
        )
        return TaskResult("failed", slug, stage, error)

    def _copy_stage(
        self,
        topic: str,
        slug: str,
        work: Path,
        tracker: CostTracker,
        logger: EventLogger,
    ) -> tuple[Script, list[Shot]]:
        script_path = work / "script.json"
        shots_path = work / "shots.json"
        if script_path.exists() and shots_path.exists():
            script = Script.model_validate_json(
                script_path.read_text(encoding="utf-8")
            )
            raw_shots = json.loads(shots_path.read_text(encoding="utf-8"))
            shots = [Shot.model_validate(item) for item in raw_shots]
            return script, shots

        provider = CopyProvider(self.config, events=logger)
        result = provider.generate(topic)
        script = result.value
        if isinstance(result.usage, dict):
            input_tokens = int(result.usage.get("prompt_tokens", 0) or 0)
            output_tokens = int(result.usage.get("completion_tokens", 0) or 0)
            total_tokens = input_tokens + output_tokens
            check_copy_tokens(
                total_tokens,
                self.config.cost_limits.max_copy_tokens,
            )
            tracker.record_copy(input_tokens, output_tokens)
        tracker.add_cost(result.cost)
        shots = build_shots(script, self.config)
        max_images = self.config.cost_limits.max_images
        if len(shots) > max_images:
            raise CostLimitExceeded(
                "cost_limit_exceeded", "max_images", len(shots), max_images
            )
        work.mkdir(parents=True, exist_ok=True)
        script_path.write_text(
            script.model_dump_json(indent=2), encoding="utf-8"
        )
        shots_path.write_text(
            json.dumps(
                [shot.model_dump() for shot in shots],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return script, shots

    def _image_stage(
        self,
        shots: list[Shot],
        work: Path,
        tracker: CostTracker,
        logger: EventLogger,
    ) -> None:
        provider = ImageProvider(
            self.config,
            work_dir=work,
            seed=int(hashlib.sha1(work.name.encode("utf-8")).hexdigest()[:8], 16),
            events=logger,
        )
        for shot in shots:
            target = (
                work / "images" / f"shot_{shot.index:03d}.jpg"
            )
            if target.exists() and target.stat().st_size > 0:
                continue
            result = provider.generate(shot, shot.index)
            tracker.record_image(1)
            tracker.add_cost(result.cost)

    def _tts_stage(
        self,
        script: Script,
        shots: list[Shot],
        work: Path,
        tracker: CostTracker,
        logger: EventLogger,
    ) -> dict[str, float]:
        total_chars = (
            len(script.hook)
            + sum(len(shot.narration) for shot in shots)
            + len(script.ending)
        )
        check_tts_chars(total_chars, self.config.cost_limits.max_tts_chars)
        audio_dir = work / "audio"
        provider = TTSProvider(
            self.config, work_dir=audio_dir, events=logger
        )
        items: list[tuple[str, str]] = [
            ("narration_hook", script.hook)
        ]
        items.extend(
            (f"narration_shot_{shot.index:03d}", shot.narration)
            for shot in shots
        )
        items.append(("narration_ending", script.ending))

        durations: dict[str, float] = {}
        for name, text in items:
            target = audio_dir / f"{name}.wav"
            if target.exists() and target.stat().st_size > 0:
                try:
                    probe_audio_duration(target)
                except RenderError:
                    target.unlink(missing_ok=True)
            if not target.exists():
                result = provider.synthesize(text, name)
                tracker.record_tts(result.tts_chars)
                tracker.add_cost(result.cost)
            key = (
                "hook"
                if name == "narration_hook"
                else "ending"
                if name == "narration_ending"
                else name.removeprefix("narration_")
            )
            durations[key] = probe_audio_duration(target)
        durations_path = audio_dir / "durations.json"
        durations_path.write_text(
            json.dumps(durations, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return durations

    def _render_stage(
        self,
        script: Script,
        shots: list[Shot],
        durations: dict[str, float],
        work: Path,
        slug: str,
        output_path: Path,
    ) -> None:
        timeline = build_timeline(
            shots,
            durations,
            self.config,
            hook=script.hook,
            ending=script.ending,
            work_dir=work,
        )
        library = BgmLibrary.from_dir(self.config.render.bgm_dir)
        if library.all:
            timeline.bgm_path = self._build_bgm_track(
                timeline, library, slug
            )
        compose(timeline, script, output_path, self.config)
        media = probe_media(output_path)
        expected = self.config.render
        if media["video_codec"] != "h264" or media["audio_codec"] != "aac":
            raise RenderError("输出编码不符合 H.264/AAC 规格")
        if (
            media["width"] != expected.width
            or media["height"] != expected.height
        ):
            raise RenderError("输出分辨率不符合规格")
        if float(media["fps"]) != expected.fps:
            raise RenderError("输出帧率不符合规格")
        if int(media["audio_sample_rate"]) != expected.audio_sample_rate:
            raise RenderError("输出音频采样率不符合规格")
        duration_seconds = float(media.get("duration_seconds") or 0.0)
        if duration_seconds <= 0:
            raise RenderError("输出视频时长非法")
        if abs(duration_seconds - timeline.final_duration_seconds) > 0.5:
            raise RenderError(
                f"输出视频时长 {duration_seconds:.3f}s "
                f"与时间轴 {timeline.final_duration_seconds:.3f}s 偏差过大"
            )
        if output_path.stat().st_size <= 0:
            raise RenderError("输出视频文件为空")
        srt_path = output_path.with_suffix(".srt")
        if not srt_path.exists() or not srt_path.read_text(
            encoding="utf-8"
        ).strip():
            raise RenderError("SRT 字幕缺失或为空")

    def _build_bgm_track(
        self,
        timeline: Timeline,
        library: BgmLibrary,
        slug: str,
    ) -> Path:
        output = (
            self.run_dir / "work" / slug / "audio" / "bgm_track.wav"
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        selected: list[Path] = []
        for index, scene in enumerate(timeline.scenes):
            path = select_bgm(library, scene.bgm_mood, index)
            if path is None:
                path = library.all[0]
            selected.append(path)

        args: list[str] = [str(find_ffmpeg_exe()), "-y"]
        filters: list[str] = []
        labels: list[str] = []
        for index, (scene, path) in enumerate(
            zip(timeline.scenes, selected)
        ):
            args += ["-stream_loop", "-1", "-i", str(path)]
            duration = scene.duration_seconds
            fade_out_start = max(0.0, duration - 0.4)
            delay_ms = int(round(scene.start_seconds * 1000))
            filters.append(
                f"[{index}:a]atrim=0:{duration:.3f},"
                f"afade=in:st=0:d=0.4,"
                f"afade=out:st={fade_out_start:.3f}:d=0.4,"
                f"adelay={delay_ms}:all=1[b{index}]"
            )
            labels.append(f"b{index}")
        _mix_audio_labels(filters, labels, "longest", "bgmout")
        filters.append(
            f"[bgmout]atrim=0:{timeline.final_duration_seconds:.3f},"
            "asetpts=N/SR/TB[bgm_final]"
        )
        script_file: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", suffix=".txt", delete=False, encoding="utf-8"
            ) as handle:
                handle.write(";".join(filters))
                script_file = Path(handle.name)
            args += [
                "-filter_complex_script",
                str(script_file),
                "-map",
                "[bgm_final]",
                "-c:a",
                "pcm_s16le",
                str(output),
            ]
            run_ffmpeg(args, timeout=self.config.app.ffmpeg_timeout_seconds)
        finally:
            if script_file is not None:
                script_file.unlink(missing_ok=True)
        return output


def load_manifest_latest(
    runner: Runner,
) -> dict[str, dict[str, object]]:
    records = read_manifest(runner.manifest_path)
    return latest_record_per_topic(records)
