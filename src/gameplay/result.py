"""结束结果收集：准确率、GameResult 构建。"""
from __future__ import annotations

from typing import Tuple

from content.models import GameResult, Grade, Status


def compute_accuracy(pure: int, far: int, total_judgments: int) -> float:
    """准确率 XX.X%，向下截取一位小数（不四舍五入）。全 PURE 必为 100.0。"""
    if total_judgments <= 0:
        return 0.0
    acc_x10 = ((pure * 10 + far * 2) * 100) // total_judgments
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
) -> GameResult:
    total = pure + far + lost
    accuracy = compute_accuracy(pure, far, total)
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
        completed_at=completed_at,
    )
