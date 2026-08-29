from __future__ import annotations

import hashlib
import re


def slugify(text: str, used_slugs: set[str] | None = None) -> str:
    raw = text.strip()
    slug = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", raw)
    slug = re.sub(r"-+", "-", slug).strip("-")
    slug = slug[:48]
    if not slug:
        slug = "video"
    if used_slugs is not None:
        if slug in used_slugs:
            digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
            slug = f"{slug}-{digest}"
        used_slugs.add(slug)
    return slug
