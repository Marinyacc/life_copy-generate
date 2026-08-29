from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class InvalidTopic:
    text: str
    reason: str


@dataclass
class TopicParseResult:
    valid: list[str] = field(default_factory=list)
    invalid: list[InvalidTopic] = field(default_factory=list)


class TopicParser:
    def __init__(self, max_topic_chars: int = 500) -> None:
        self.max_topic_chars = max_topic_chars

    def parse(self, path: str | Path) -> TopicParseResult:
        text = Path(path).read_text(encoding="utf-8-sig")
        text = text.lstrip("\ufeff")
        result = TopicParseResult()
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if len(line) > self.max_topic_chars:
                result.invalid.append(InvalidTopic(text=line, reason="too_long"))
                continue
            result.valid.append(line)
        return result
