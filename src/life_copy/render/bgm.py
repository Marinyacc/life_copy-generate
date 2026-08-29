from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

SUPPORTED_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}


class BgmLibrary(BaseModel):
    moods: dict[str, list[Path]]

    @property
    def all(self) -> list[Path]:
        seen: set[Path] = set()
        result: list[Path] = []
        for paths in self.moods.values():
            for path in paths:
                if path not in seen:
                    seen.add(path)
                    result.append(path)
        return result

    @classmethod
    def from_dir(cls, directory: str | Path) -> "BgmLibrary":
        root = Path(directory)
        moods: dict[str, list[Path]] = {}
        if root.exists():
            for path in sorted(root.iterdir()):
                if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
                    mood = path.stem.split("__", 1)[0] if "__" in path.stem else "unknown"
                    moods.setdefault(mood, []).append(path)
        return cls(moods=moods)


def select_bgm(
    library: BgmLibrary, mood: str, index: int
) -> Path | None:
    files = library.moods.get(mood, [])
    if not files:
        files = library.all
    if not files:
        return None
    return files[index % len(files)]


def build_duck_filter(duck_level_db: float) -> str:
    level = abs(duck_level_db)
    return (
        "[1:a]asplit=2[narration][sc];"
        "[0:a][sc]sidechaincompress="
        f"threshold=0.05:ratio={level:.0f}:attack=200:release=1000"
        "[bgm_ducked];"
        "[narration][bgm_ducked]amix=inputs=2:duration=first:normalize=0[out]"
    )
