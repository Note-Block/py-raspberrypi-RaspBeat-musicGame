"""分数评分：S/A/B/C/D。只输入 score。"""
from __future__ import annotations

from content.models import Grade

# 排序 S > A > B > C > D（索引越大越优）
GRADE_ORDER = [Grade.D, Grade.C, Grade.B, Grade.A, Grade.S]


def grade_for_score(score: int) -> Grade:
    if score == 1000:
        return Grade.S
    if score >= 900:
        return Grade.A
    if score >= 700:
        return Grade.B
    if score >= 500:
        return Grade.C
    return Grade.D


def compare_grade(a: Grade, b: Grade) -> int:
    """返回正数表示 a 优于 b。"""
    return GRADE_ORDER.index(a) - GRADE_ORDER.index(b)
