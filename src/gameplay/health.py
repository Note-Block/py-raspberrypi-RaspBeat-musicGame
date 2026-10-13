"""血量系统。只处理 PURE +2 / FAR +1 / LOST -10，范围 0~100。"""
from __future__ import annotations

from config import CONFIG
from content.models import JudgmentType


def clamp_health(value: int) -> int:
    return max(CONFIG.JUDGE.HEALTH_MIN, min(CONFIG.JUDGE.HEALTH_MAX, value))


def apply_health(current: int, result: JudgmentType) -> int:
    delta = {
        JudgmentType.PURE: CONFIG.JUDGE.PURE_HEALTH,
        JudgmentType.FAR: CONFIG.JUDGE.FAR_HEALTH,
        JudgmentType.LOST: CONFIG.JUDGE.LOST_HEALTH,
    }[result]
    return clamp_health(current + delta)


class Health:
    def __init__(self) -> None:
        self.value = CONFIG.JUDGE.START_HEALTH

    def apply(self, result: JudgmentType) -> int:
        self.value = apply_health(self.value, result)
        return self.value

    def reset(self) -> None:
        self.value = CONFIG.JUDGE.START_HEALTH
