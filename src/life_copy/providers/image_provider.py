from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

from life_copy.config import AppConfig
from life_copy.providers.client import (
    EventLogger,
    ProviderError,
    ProviderResult,
    ProviderRetryableError,
    SiliconFlowClient,
    execute_with_fallback,
)
from life_copy.render.shot_planner import Shot


def validate_image(path: Path, config: AppConfig) -> None:
    if path.stat().st_size == 0:
        raise ValueError("图片文件为空")
    try:
        with Image.open(path) as image:
            image.verify()
            width, height = image.size
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"无法解码图片: {exc}") from exc
    if width <= 0 or height <= 0:
        raise ValueError("图片尺寸非法")
    ratio = width / height
    if abs(ratio - 16 / 9) > 0.01:
        raise ValueError(f"宽高比 {ratio:.4f} 不是 16:9")
    if width > config.image.max_width or height > config.image.max_height:
        raise ValueError("图片超过允许的最大尺寸")


class ImageProvider:
    stage = "image"

    def __init__(
        self,
        config: AppConfig,
        work_dir: str | Path,
        seed: int = 0,
        events: EventLogger | None = None,
    ) -> None:
        self.config = config
        self.work_dir = Path(work_dir)
        self.seed = seed
        self.client = SiliconFlowClient(config)
        self.events = events
        self._last_request_at: float | None = None

    def _wait_for_rate_limit(self) -> None:
        if self._last_request_at is None:
            return
        elapsed = time.monotonic() - self._last_request_at
        wait_seconds = self.config.image.rate_limit_interval_seconds - elapsed
        if wait_seconds > 0:
            time.sleep(wait_seconds)

    def generate(
        self, shot: Shot, shot_index: int
    ) -> ProviderResult[Path]:
        topic_slug = self.work_dir.name

        def request(model: Any) -> ProviderResult[Path]:
            self._wait_for_rate_limit()
            self._last_request_at = time.monotonic()
            payload = {
                "model": model.name,
                "prompt": f"{self.config.image.style_prefix}。{shot.image_prompt}",
                "image_size": self.config.image.image_size,
                "output_format": self.config.image.output_format,
                "seed": self.seed + shot_index - 1,
            }
            response = self.client.post_json("/images/generations", payload)
            body = response.json()
            url: str | None = None
            if isinstance(body, dict):
                images = body.get("images") or []
                if images and isinstance(images[0], dict):
                    url = images[0].get("url")
            if not url:
                raise ProviderRetryableError(
                    "图片响应缺少 images[0].url", reason="invalid_image_response"
                )
            extension = "jpg" if self.config.image.output_format == "jpeg" else self.config.image.output_format
            target = (
                self.work_dir / "images" / f"shot_{shot_index:03d}.{extension}"
            )
            return self._download(model, url, target)

        return execute_with_fallback(
            self.config,
            self.config.image.models,
            self.stage,
            topic_slug,
            self.events,
            request,
            max_attempts=self.config.image.max_attempts_per_image,
            rate_limit_retry_after_seconds=(
                self.config.image.rate_limit_retry_after_seconds
            ),
        )

    def _download(
        self, model: Any, url: str, target: Path
    ) -> ProviderResult[Path]:
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(target.suffix + ".part")
        try:
            response = self.client.get(
                url, timeout=self.config.image.download_timeout_seconds
            )
            part.write_bytes(response.content)
            validate_image(part, self.config)
            part.replace(target)
            return ProviderResult(
                value=target,
                model=model.name,
                cost=model.cost_per_image,
            )
        except ProviderError:
            part.unlink(missing_ok=True)
            raise
        except Exception as exc:
            part.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            raise ProviderRetryableError(
                f"图片下载或校验失败: {exc}", reason="invalid_image_download"
            ) from exc
