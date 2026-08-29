from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from life_copy.config import SafetyConfig


@dataclass(frozen=True)
class SafetyDecision:
    blocked: bool
    reason: str | None = None


class SafetyFilter:
    def __init__(self, config: SafetyConfig) -> None:
        self.config = config
        self.patterns: list[str] = []
        if config.block_violence:
            self.patterns += [
                r"爆炸物",
                r"极端暴力",
                r"暴力行为",
                r"伤害他人",
                r"制作炸弹",
            ]
        if config.block_illegal:
            self.patterns += [
                r"毒品",
                r"违禁品",
                r"走私",
                r"诈骗",
                r"洗钱",
                r"非法交易",
            ]
        if config.block_sensitive_politics:
            self.patterns += [r"颠覆国家", r"分裂国家", r"政治敏感事件"]
        self.keywords = self._load_keywords(config.blocked_keywords_file)

    @staticmethod
    def _load_keywords(path: str | Path | None) -> list[str]:
        if path is None:
            return []
        p = Path(path)
        if not p.exists():
            return []
        return [
            line.strip()
            for line in p.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def check(self, topic: str) -> SafetyDecision:
        for pattern in self.patterns:
            if re.search(pattern, topic):
                return SafetyDecision(blocked=True, reason="blocked_by_local_rule")
        for keyword in self.keywords:
            if keyword in topic:
                return SafetyDecision(blocked=True, reason="blocked_by_local_rule")
        return SafetyDecision(blocked=False, reason=None)
