from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import wave
from pathlib import Path

import imageio_ffmpeg


class RenderError(Exception):
    pass


def find_ffmpeg_exe() -> Path:
    return Path(imageio_ffmpeg.get_ffmpeg_exe())


def find_ffprobe_exe() -> Path | None:
    try:
        return Path(imageio_ffmpeg.get_ffprobe_exe())
    except (AttributeError, RuntimeError):
        return None


def run_ffmpeg(
    args: list[str | Path],
    timeout: float,
    *,
    show_progress: bool = True,
) -> subprocess.CompletedProcess:
    command = [str(argument) for argument in args]
    normalized: list[str] = []
    index = 0
    while index < len(command):
        if (
            command[index] == "-s"
            and index + 2 < len(command)
            and command[index + 1].isdigit()
            and command[index + 2].isdigit()
        ):
            normalized.append("-s")
            normalized.append(f"{command[index + 1]}x{command[index + 2]}")
            index += 3
            continue
        normalized.append(command[index])
        index += 1
    process = subprocess.Popen(
        normalized,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        errors="replace",
    )
    if process.stderr is None:
        process.kill()
        raise RenderError("无法读取 FFmpeg 错误输出")

    started_at = time.monotonic()
    stderr_lines: list[str] = []
    while True:
        if time.monotonic() - started_at > timeout:
            process.kill()
            process.wait()
            raise RenderError(
                f"FFmpeg 超时: 超过 {timeout:g} 秒未完成"
            )
        line = process.stderr.readline()
        if line:
            stderr_lines.append(line.rstrip())
            if len(stderr_lines) > 30:
                stderr_lines.pop(0)
            if show_progress:
                match = re.search(
                    r"time=(\d+:\d+:\d+(?:\.\d+)?)",
                    line,
                )
                if match:
                    sys.stderr.write(f"\rFFmpeg 进度: {match.group(1)}")
                    sys.stderr.flush()
            continue
        if process.poll() is not None:
            break

    return_code = process.wait()
    if show_progress:
        sys.stderr.write("\n")
        sys.stderr.flush()
    if return_code != 0:
        detail = "\n".join(stderr_lines[-30:])[-2000:]
        raise RenderError(f"FFmpeg 执行失败: {detail}")
    return subprocess.CompletedProcess(
        normalized,
        return_code,
        stdout="",
        stderr="\n".join(stderr_lines),
    )


def build_final_ffmpeg_args(
    *,
    input_path: Path,
    output_path: Path,
    video_codec: str,
    audio_codec: str,
    crf: int,
    pixel_format: str,
    fps: int,
    width: int,
    height: int,
    audio_bitrate: str,
    audio_sample_rate: int,
    preset: str = "medium",
) -> list[str]:
    return [
        "-i",
        str(input_path),
        "-c:v",
        video_codec,
        "-preset",
        preset,
        "-crf",
        str(crf),
        "-pix_fmt",
        pixel_format,
        "-r",
        str(fps),
        "-s",
        str(width),
        str(height),
        "-c:a",
        audio_codec,
        "-b:a",
        audio_bitrate,
        "-ar",
        str(audio_sample_rate),
        "-movflags",
        "+faststart",
        str(output_path),
    ]


def _parse_fps(value: str | None) -> float:
    if not value:
        return 0.0
    if "/" in value:
        numerator, denominator = value.split("/", 1)
        try:
            if float(denominator) == 0:
                return 0.0
            return round(float(numerator) / float(denominator), 3)
        except ValueError:
            return 0.0
    try:
        return float(value)
    except ValueError:
        return 0.0


def _probe_with_ffmpeg(path: Path) -> dict[str, object]:
    args = [str(find_ffmpeg_exe()), "-hide_banner", "-i", str(path)]
    result = subprocess.run(
        args,
        capture_output=True,
        text=True,
        check=False,
    )
    stderr = result.stderr or ""
    duration = 0.0
    video_codec = ""
    audio_codec = ""
    width = 0
    height = 0
    fps = 0.0
    sample_rate = 0
    for line in stderr.splitlines():
        match = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", line)
        if match:
            hours = int(match.group(1))
            minutes = int(match.group(2))
            seconds = float(match.group(3))
            duration = hours * 3600 + minutes * 60 + seconds
        video_match = re.search(
            r"Stream #0:\d+(?:\[[^\]]*\])?(?:\([^)]*\))?: Video: (\w+)",
            line,
        )
        if video_match:
            video_codec = video_match.group(1)
            after_video = line[line.find("Video:") :]
            size_match = re.search(r"(\d{3,})x(\d{3,})", after_video)
            if size_match:
                width = int(size_match.group(1))
                height = int(size_match.group(2))
            fps_match = re.search(r"(\d+(?:\.\d+)?) fps", after_video)
            if fps_match:
                fps = float(fps_match.group(1))
        audio_match = re.search(
            r"Stream #0:\d+(?:\[[^\]]*\])?(?:\([^)]*\))?: Audio: (\w+)",
            line,
        )
        if audio_match:
            audio_codec = audio_match.group(1)
            rate_match = re.search(r"(\d+) Hz", line)
            if rate_match:
                sample_rate = int(rate_match.group(1))
    if not video_codec or not audio_codec:
        raise RenderError(f"ffmpeg 无法读取媒体信息: {stderr.strip()[-1000:]}")
    return {
        "video_codec": video_codec,
        "audio_codec": audio_codec,
        "width": width,
        "height": height,
        "fps": fps,
        "audio_sample_rate": sample_rate,
        "duration_seconds": duration,
    }


def probe_media(path: str | Path) -> dict[str, object]:
    target = Path(path)
    ffprobe = find_ffprobe_exe()
    if ffprobe is None:
        return _probe_with_ffmpeg(target)
    result = subprocess.run(
        [
            str(ffprobe),
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(target),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RenderError(f"ffprobe 探测失败: {result.stderr.strip()[-1000:]}")
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None or audio is None:
        raise RenderError("输出缺少视频或音频流")
    duration = data.get("format", {}).get("duration")
    if duration is None:
        duration = video.get("duration") or audio.get("duration") or 0.0
    return {
        "video_codec": video.get("codec_name", ""),
        "audio_codec": audio.get("codec_name", ""),
        "width": int(video.get("width", 0)),
        "height": int(video.get("height", 0)),
        "fps": _parse_fps(
            video.get("avg_frame_rate") or video.get("r_frame_rate")
        ),
        "audio_sample_rate": int(audio.get("sample_rate", 0)),
        "duration_seconds": float(duration or 0.0),
    }


def probe_audio_duration(path: str | Path) -> float:
    target = Path(path)
    ffprobe = find_ffprobe_exe()
    if ffprobe is not None:
        try:
            info = probe_media(target)
            return float(info["duration_seconds"])
        except (RenderError, ValueError):
            pass
    if target.suffix.lower() == ".wav":
        with wave.open(str(target), "rb") as handle:
            frames = handle.getnframes()
            rate = handle.getframerate()
            if rate:
                duration = frames / rate
                channels = handle.getnchannels()
                sample_width = handle.getsampwidth()
                if channels and sample_width:
                    bytes_per_second = rate * channels * sample_width
                    max_duration = target.stat().st_size / bytes_per_second
                    duration = min(duration, max_duration)
                return duration
    raise RenderError(f"无法探测音频时长: {target}")


def duck_background_music(
    bgm_path: str | Path,
    narration_path: str | Path,
    output_path: str | Path,
    duck_level_db: float,
) -> Path:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    level = abs(duck_level_db)
    filter_graph = (
        "[1:a]asplit=2[narration][sc];"
        "[0:a][sc]sidechaincompress="
        f"threshold=0.05:ratio={level:.0f}:attack=200:release=1000"
        "[bgm_ducked];"
        "[narration][bgm_ducked]amix=inputs=2:duration=first:normalize=0[out]"
    )
    args = [
        str(find_ffmpeg_exe()),
        "-y",
        "-i",
        str(bgm_path),
        "-i",
        str(narration_path),
        "-filter_complex",
        filter_graph,
        "-map",
        "[out]",
        "-c:a",
        "pcm_s16le",
        str(output),
    ]
    run_ffmpeg(args, timeout=600)
    return output
