from __future__ import annotations

import tempfile
from pathlib import Path

from life_copy.config import AppConfig
from life_copy.models import Script
from life_copy.render.ffmpeg import find_ffmpeg_exe, run_ffmpeg
from life_copy.render.subtitles import (
    build_ass,
    build_srt,
    build_subtitle_cues,
)
from life_copy.render.timeline import Scene, Timeline


def _escape_filter_path(path: str | Path) -> str:
    value = str(Path(path)).replace("\\", "/")
    value = value.replace(":", "\\:").replace("'", "\\'").replace("%", "\\%")
    return value


def _resolve_font_path(config: AppConfig) -> Path | None:
    candidates = [
        config.render.subtitle_font,
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "assets/fonts/NotoSansCJKsc-Regular.otf",
    ]
    for candidate in candidates:
        path = Path(candidate)
        if path.exists():
            return path
    return None


def _font_name(path: Path | None) -> str:
    if path is None:
        return "Microsoft YaHei"
    name = path.name.lower()
    if "msyh" in name or "yahei" in name:
        return "Microsoft YaHei"
    if "simhei" in name or "hei" in name:
        return "SimHei"
    if "noto" in name:
        return "Noto Sans CJK SC"
    return "Microsoft YaHei"


def _subtitle_margin_v(config: AppConfig) -> int:
    raw = config.render.subtitle_margin_v
    if raw.endswith("%"):
        try:
            percent = float(raw[:-1])
            return int(config.render.height * percent / 100)
        except ValueError:
            pass
    try:
        return int(raw)
    except ValueError:
        return int(config.render.height * 0.08)


def build_filtergraph(
    scene_count: int,
    width: int,
    height: int,
    fps: int,
    transition_duration: float,
    subtitle_path: str | Path,
    zoompan_input_scale: float = 1.5,
) -> str:
    parts: list[str] = []
    frames = 150
    scale_width = max(1, int(round(width * zoompan_input_scale)))
    scale_height = max(1, int(round(height * zoompan_input_scale)))
    for index in range(scene_count):
        parts.append(
            f"[{index}:v]scale={scale_width}:{scale_height},"
            f"zoompan=z='min(zoom+0.0012,1.06)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={width}x{height}:fps={fps},"
            f"format=yuv420p,setsar=1[v{index}]"
        )
    if scene_count == 1:
        parts.append("[v0]null[vout]")
    else:
        for index in range(1, scene_count):
            first = f"x{index - 1}" if index > 1 else "v0"
            label = "vout" if index == scene_count - 1 else f"x{index}"
            offset = index * 5.0 - index * transition_duration
            parts.append(
                f"[{first}][v{index}]xfade=transition=fade:"
                f"duration={transition_duration}:offset={offset:.3f}[{label}]"
            )
    parts.append(
        f"[vout]subtitles=filename='{_escape_filter_path(subtitle_path)}'[vsub]"
    )
    parts.append(
        "[0:a]anull[a0];[1:a]anull[a1];"
        "[a0][a1]amix=inputs=2:duration=longest:normalize=0[narr];"
        "[narr]asplit=2[narr1][sc];"
        "[2:a]aformat=channel_layouts=stereo[bgm];"
        "[bgm][sc]sidechaincompress=threshold=0.05:ratio=20:attack=200:release=1000"
        "[bgmduck];"
        "[narr1][bgmduck]amix=inputs=2:duration=first:normalize=0[afinal]"
    )
    return ";".join(parts)


def _mix_audio_labels(
    parts: list[str], labels: list[str], duration: str, out: str
) -> None:
    if len(labels) == 1:
        parts.append(f"[{labels[0]}]anull[{out}]")
        return
    queue = list(labels)
    counter = 0
    while len(queue) > 1:
        next_queue: list[str] = []
        for index in range(0, len(queue), 2):
            if index + 1 < len(queue):
                label = f"mix{counter}"
                parts.append(
                    f"[{queue[index]}][{queue[index + 1]}]"
                    f"amix=inputs=2:duration={duration}:normalize=0[{label}]"
                )
                next_queue.append(label)
            else:
                next_queue.append(queue[index])
            counter += 1
        queue = next_queue
    if queue[0] != out:
        parts.append(f"[{queue[0]}]anull[{out}]")


def _build_compose_filtergraph(
    timeline: Timeline,
    config: AppConfig,
    ass_path: Path,
) -> str:
    width = config.render.width
    height = config.render.height
    fps = config.render.fps
    transition = config.render.transition_duration
    final_duration = timeline.final_duration_seconds
    scenes = timeline.scenes
    parts: list[str] = []

    for index, scene in enumerate(scenes):
        if scene.kind == "shot" and scene.image_path and scene.image_path.exists():
            frames = max(1, int(round(scene.duration_seconds * fps)))
            zoom = config.render.zoompan_max_zoom
            if zoom <= 1.0:
                parts.append(
                    f"[{index}:v]loop=loop=-1:size=1,"
                    f"trim=duration={scene.duration_seconds:.3f},"
                    f"setpts=PTS-STARTPTS,"
                    f"scale={width}:{height},"
                    f"format=yuv420p,setsar=1,settb=AVTB,fps={fps}[v{index}]"
                )
            else:
                scale_width = max(
                    1, int(round(width * config.render.zoompan_input_scale))
                )
                scale_height = max(
                    1, int(round(height * config.render.zoompan_input_scale))
                )
                parts.append(
                    f"[{index}:v]scale={scale_width}:{scale_height},"
                    f"zoompan=z='min(zoom+0.0012,{zoom})':"
                    f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                    f"d={frames}:s={width}x{height}:fps={fps},"
                    f"format=yuv420p,setsar=1,settb=AVTB,fps={fps}[v{index}]"
                )
        else:
            parts.append(
                f"[{index}:v]trim=duration={scene.duration_seconds:.3f},"
                f"setpts=PTS-STARTPTS,format=yuv420p,setsar=1,"
                f"settb=AVTB,fps={fps}[v{index}]"
            )

    if len(scenes) == 1:
        parts.append("[v0]null[vout]")
    elif transition <= 0:
        inputs = "".join(f"[v{index}]" for index in range(len(scenes)))
        parts.append(
            f"{inputs}concat=n={len(scenes)}:v=1:a=0[vout]"
        )
    else:
        for index in range(1, len(scenes)):
            first = f"x{index - 1}" if index > 1 else "v0"
            label = "vout" if index == len(scenes) - 1 else f"x{index}"
            offset = scenes[index].start_seconds
            parts.append(
                f"[{first}][v{index}]xfade=transition=fade:"
                f"duration={transition:.3f}:offset={offset:.3f}[{label}]"
            )

    font_path = _resolve_font_path(config)
    subtitle_filter = f"subtitles=filename='{_escape_filter_path(ass_path)}'"
    if font_path is not None:
        subtitle_filter += f":fontsdir='{_escape_filter_path(font_path.parent)}'"
    parts.append(f"[vout]{subtitle_filter}[vsub]")

    audio_start = len(scenes)
    narration_labels: list[str] = []
    for index, scene in enumerate(scenes):
        label = f"na{index}"
        source_index = audio_start + index
        delay_ms = int(round(scene.start_seconds * 1000))
        if scene.narration_path and scene.narration_path.exists():
            parts.append(
                f"[{source_index}:a]aresample=48000,"
                "aformat=channel_layouts=stereo,"
                f"adelay={delay_ms}:all=1[{label}]"
            )
        else:
            parts.append(
                f"[{source_index}:a]aresample=48000,"
                "aformat=channel_layouts=stereo,"
                f"atrim=0:{scene.duration_seconds:.3f},asetpts=PTS-STARTPTS,"
                f"adelay={delay_ms}:all=1[{label}]"
            )
        narration_labels.append(label)
    _mix_audio_labels(
        parts, narration_labels, "longest", "narr"
    )
    parts.append(
        f"[narr]atrim=0:{final_duration:.3f},asetpts=N/SR/TB[narr_trimmed]"
    )

    if timeline.bgm_path and timeline.bgm_path.exists():
        bgm_index = audio_start + len(scenes)
        parts.append(
            f"[{bgm_index}:a]aresample=48000,"
            "aformat=channel_layouts=stereo,"
            f"atrim=0:{final_duration:.3f},asetpts=N/SR/TB[bgmr]"
        )
        parts.append(
            "[bgmr][narr_trimmed]sidechaincompress="
            "threshold=0.05:ratio=20:attack=200:release=1000[bgmduck]"
        )
        parts.append(
            "[narr_trimmed][bgmduck]amix=inputs=2:duration=first:normalize=0[afinal]"
        )
    else:
        parts.append("[narr_trimmed]anull[afinal]")

    return ";".join(parts)


def compose(
    timeline: Timeline,
    script: Script,
    output: str | Path,
    config: AppConfig,
) -> Path:
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = output_path.with_name(output_path.name + ".part.mp4")
    cues = build_subtitle_cues(timeline, config)
    srt_path = output_path.with_suffix(".srt")
    srt_path.write_text(build_srt(cues), encoding="utf-8")

    ass_path = output_path.with_suffix(".ass")
    font_path = _resolve_font_path(config)
    ass_path.write_text(
        build_ass(
            cues,
            width=config.render.width,
            height=config.render.height,
            margin_v=_subtitle_margin_v(config),
            fontsize=config.render.subtitle_font_size,
            fontname=_font_name(font_path),
        ),
        encoding="utf-8",
    )

    scenes = timeline.scenes
    args: list[str] = [str(find_ffmpeg_exe()), "-y"]
    for scene in scenes:
        if scene.kind == "shot" and scene.image_path and scene.image_path.exists():
            args += ["-i", str(scene.image_path)]
        else:
            args += [
                "-f",
                "lavfi",
                "-i",
                f"color=c=black:s={config.render.width}x{config.render.height}:r={config.render.fps}",
            ]
    for scene in scenes:
        if scene.narration_path and scene.narration_path.exists():
            args += ["-i", str(scene.narration_path)]
        else:
            args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    if timeline.bgm_path and timeline.bgm_path.exists():
        args += ["-i", str(timeline.bgm_path)]

    script_file: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", suffix=".txt", delete=False, encoding="utf-8"
        ) as handle:
            handle.write(_build_compose_filtergraph(timeline, config, ass_path))
            script_file = Path(handle.name)
        args += [
            "-filter_complex_script",
            str(script_file),
            "-map",
            "[vsub]",
            "-map",
            "[afinal]",
            "-t",
            f"{timeline.final_duration_seconds:.3f}",
            "-c:v",
            config.render.video_codec,
            "-preset",
            config.render.preset,
            "-crf",
            str(config.render.video_crf),
            "-pix_fmt",
            config.render.pixel_format,
            "-r",
            str(config.render.fps),
            "-s",
            f"{config.render.width}x{config.render.height}",
            "-c:a",
            config.render.audio_codec,
            "-b:a",
            config.render.audio_bitrate,
            "-ar",
            str(config.render.audio_sample_rate),
            "-movflags",
            "+faststart",
            str(part_path),
        ]
        run_ffmpeg(args, timeout=config.app.ffmpeg_timeout_seconds)
        part_path.replace(output_path)
    except Exception:
        part_path.unlink(missing_ok=True)
        raise
    finally:
        ass_path.unlink(missing_ok=True)
        if script_file is not None:
            script_file.unlink(missing_ok=True)
    return output_path
