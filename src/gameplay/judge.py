"""纯判定算法（不依赖硬件、不修改 framebuffer）。

时间均为 Game tick（100us）。判定窗口（数值见 CONFIG.JUDGE）：
- PURE：|Δt| <= PURE_WINDOW_MS
- FAR：PURE_WINDOW_MS < |Δt| <= FAR_WINDOW_MS
- 过早 LOST：-TOO_EARLY_IGNORE_MS <= Δt < -FAR_WINDOW_MS
- 过早忽略：Δt < -TOO_EARLY_IGNORE_MS
- 超过 +FAR_WINDOW_MS 未按 -> 自动 LOST
- Tail 无 FAR，只有 PURE / LOST
"""
from __future__ import annotations

from typing import Optional

from config import CONFIG, ms_to_tick
from content.models import InputEvent, InputType, JudgmentKind, JudgmentType, JudgmentUnit

PURE_WINDOW_TICK = ms_to_tick(CONFIG.JUDGE.PURE_WINDOW_MS)       # 250
FAR_WINDOW_TICK = ms_to_tick(CONFIG.JUDGE.FAR_WINDOW_MS)         # 1000
EARLY_IGNORE_TICK = ms_to_tick(CONFIG.JUDGE.TOO_EARLY_IGNORE_MS)  # 1500


def judge_down(down_tick: int, target_tick: int) -> Optional[JudgmentType]:
    """Head/单键的 DOWN 判定。返回 None 表示忽略或尚未到可判时间。"""
    dt = down_tick - target_tick
    if dt < -EARLY_IGNORE_TICK:
        return None                       # 过早，忽略
    if dt < -FAR_WINDOW_TICK:
        return JudgmentType.LOST          # [-150,-100)ms
    if dt < -PURE_WINDOW_TICK:
        return JudgmentType.FAR           # [-100,-25)ms
    if dt <= PURE_WINDOW_TICK:
        return JudgmentType.PURE          # [-25,+25]ms
    if dt <= FAR_WINDOW_TICK:
        return JudgmentType.FAR           # (+25,+100]ms
    return None                           # 过晚，等待自动 LOST


def judge_tail(up_tick: int, target_tick: int) -> JudgmentType:
    """长键 Tail 的 UP 判定。无 FAR。"""
    dt = up_tick - target_tick
    if dt < -FAR_WINDOW_TICK:
        return JudgmentType.LOST          # 提前抬起
    if dt <= FAR_WINDOW_TICK:
        return JudgmentType.PURE          # |Δt| <= 100ms
    return JudgmentType.LOST              # 过晚抬起


def judge(unit: JudgmentUnit, event: InputEvent) -> Optional[JudgmentType]:
    """按单元类型分发判定。"""
    if unit.kind is JudgmentKind.TAIL:
        return judge_tail(event.game_tick, unit.target_time)
    return judge_down(event.game_tick, unit.target_time)


def is_overdue(unit: JudgmentUnit, now_tick: int) -> bool:
    """到达 target + FAR_WINDOW 仍未判定 -> 自动 LOST。"""
    return now_tick > unit.target_time + FAR_WINDOW_TICK
