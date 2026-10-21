"""屏幕共享的小工具函数。"""
from __future__ import annotations

from config import tick_to_ms


def format_score4(score: int) -> str:
    """分数 4 位显示，0 占位：987 / 087 / 007。"""
    return f"{score:04d}"


def format_score_result(score: int) -> str:
    """结算分数 4 位：千位为 0 时用空格占位（987 -> ' 987'），非 0 显示（1000 -> '1000'）。"""
    thousands = score // 1000
    head = str(thousands) if thousands else " "
    return f"{head}{score % 1000:03d}"


def format_mmss(tick: int) -> str:
    """Game tick -> mm:ss。"""
    total_sec = int(tick_to_ms(tick) // 1000)
    mm = total_sec // 60
    ss = total_sec % 60
    return f"{mm:02d}:{ss:02d}"


def format_combo(combo: int) -> str:
    """Combo 显示：x0 / x1 / x10 / x1000…… 无多余前导 0。"""
    return f"x{combo}"
