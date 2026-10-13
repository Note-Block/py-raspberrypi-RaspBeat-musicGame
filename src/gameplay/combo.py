"""连击系统。PURE/FAR +1；LOST 归零；记录最大连击。"""
from __future__ import annotations

from content.models import JudgmentType


class Combo:
    def __init__(self) -> None:
        self.current = 0
        self.max = 0

    def on_result(self, result: JudgmentType) -> int:
        if result is JudgmentType.LOST:
            self.current = 0
        else:
            self.current += 1
            self.max = max(self.max, self.current)
        return self.current

    def reset(self) -> None:
        self.current = 0
        self.max = 0
