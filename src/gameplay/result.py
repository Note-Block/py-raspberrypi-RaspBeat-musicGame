"""结束结果收集：准确率、GameResult 构建。"""
from __future__ import annotations

from typing import Tuple

from content.models import GameResult, Grade, Status


def compute_accuracy(pure: int, total_judgments: int) -> float:
    """准确率 XX.X%，向下截取一位小数（不四舍五入）。全 PURE 必为 100.0。

    公式 = PURE / 已判定 key（含 FAR 与 LOST）× 100%。
    """
    if total_judgments <= 0:
        return 0.0
    acc_x10 = (pure * 1000) // total_judgments
    return acc_x10 / 10.0


def build_result(
    song_id: str,
    score: int,
    grade: Grade,
    status: Status,
    pure: int,
    far: int,
    lost: int,
    max_combo: int,
    health_history: Tuple[Tuple[int, int], ...],
    completed_at: str,
    accuracy_history: Tuple[Tuple[int, int], ...] = (),
) -> GameResult:
    total = pure + far + lost
    accuracy = compute_accuracy(pure, total)
    return GameResult(
        song_id=song_id,
        score=score,
        grade=grade,
        status=status,
        pure=pure,
        far=far,
        lost=lost,
        accuracy=accuracy,
        max_combo=max_combo,
        health_history=health_history,
        accuracy_history=accuracy_history,
        completed_at=completed_at,
    )
