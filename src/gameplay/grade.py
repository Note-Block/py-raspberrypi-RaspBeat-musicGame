"""准确率评分：S/A/B/C/D。只输入准确率（百分比，0~100 精确值）。"""
from __future__ import annotations

from content.models import Grade

# 排序 S > A > B > C > D（索引越大越优）
GRADE_ORDER = [Grade.D, Grade.C, Grade.B, Grade.A, Grade.S]


def grade_for_accuracy(accuracy: float) -> Grade:
    """按准确率定级（精确值判定）：
    S：98~100，A：90~97.9…，B：80~89.9…，C：60~79.9…，D：0~59.9…。
    """
    if accuracy >= 98.0:
        return Grade.S
    if accuracy >= 90.0:
        return Grade.A
    if accuracy >= 80.0:
        return Grade.B
    if accuracy >= 60.0:
        return Grade.C
    return Grade.D


def compare_grade(a: Grade, b: Grade) -> int:
    """返回正数表示 a 优于 b。"""
    return GRADE_ORDER.index(a) - GRADE_ORDER.index(b)
