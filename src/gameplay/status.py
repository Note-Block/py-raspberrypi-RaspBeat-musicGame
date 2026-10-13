"""通关状态：P/F/C/L。状态不依据 Grade 决定。"""
from __future__ import annotations

from content.models import Status

# 排序 P > F > C > L（索引越大越优）
STATUS_ORDER = [Status.L, Status.C, Status.F, Status.P]


def status_for(
    health: int,
    score: int,
    pure: int,
    far: int,
    lost: int,
    max_combo: int,
    total_judgments: int,
) -> Status:
    if health <= 0:
        return Status.L
    if (
        score == 1000
        and pure == total_judgments
        and far == 0
        and lost == 0
        and max_combo == total_judgments
    ):
        return Status.P
    if (
        score < 1000
        and pure + far == total_judgments
        and lost == 0
        and max_combo == total_judgments
    ):
        return Status.F
    return Status.C  # 完整结束且存在 LOST


def compare_status(a: Status, b: Status) -> int:
    """返回正数表示 a 优于 b。"""
    return STATUS_ORDER.index(a) - STATUS_ORDER.index(b)
