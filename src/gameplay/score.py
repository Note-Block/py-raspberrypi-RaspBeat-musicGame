"""得分系统。满分 1000；FAR/LOST 后不得为 1000。

内部使用定点：PURE=2, FAR=1, LOST=0。
raw = weight_sum * 1000 / (2 * TotalJudgments)，十进制四舍五入（0.5 向上）。
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from config import CONFIG
from content.models import JudgmentType

WEIGHT = {JudgmentType.PURE: 2, JudgmentType.FAR: 1, JudgmentType.LOST: 0}


def weight_of(result: JudgmentType) -> int:
    return WEIGHT[result]


def final_score(weight_sum: int, total_judgments: int, had_far_or_lost: bool) -> int:
    """由权重和计算最终分数。全 PURE 强制 1000；存在 FAR/LOST 时不为 1000。"""
    full = CONFIG.JUDGE.FULL_SCORE
    if total_judgments <= 0:
        return 0
    raw = Decimal(weight_sum) * Decimal(full) / (Decimal(2) * Decimal(total_judgments))
    score = int(raw.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if score > full:
        score = full
    if had_far_or_lost and score >= full:
        score = full - 1
    return score


def per_judgment_score(total_judgments: int) -> float:
    """每个 Judgment Unit 的满分分值（1000 / TotalJudgments）。"""
    if total_judgments <= 0:
        return 0.0
    return CONFIG.JUDGE.FULL_SCORE / total_judgments
