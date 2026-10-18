"""透视谱面渲染几何（L1~L5 是唯一几何基准）。

- 边界查表：每个逻辑 Y=1..64 的 L1~L5 边界 x。
- 静态轨道线与投影 Note 共用同一套边界计算函数。
- s=0 消失点（屏幕顶 Y=64），s=s_judge 判定线（Y=10）。
- y(s) = 64 - 63*s；s_judge = (64-10)/63 = 54/63。
- 音乐时间 -> s：u = (t - spawn)/600ms，E(u)=u^2；spawn = target - 600ms。
- 越过 target 后线性延续（位置/速度连续），Note 继续向 Y=1 下落离屏。
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from config import CONFIG, ms_to_tick, tick_to_ms
from .framebuffer import Framebuffer

Point = Tuple[float, float]

JUDGE_Y = CONFIG.RENDER.JUDGE_LINE_Y
S_JUDGE = (64 - JUDGE_Y) / 63.0
ADVANCE_TICK = ms_to_tick(CONFIG.TIMING.NOTE_ADVANCE_MS)

# 边界线：top(y=1) -> bottom(y=64)
_LINES = {
    "L1": (1, 64),
    "L2": (33, 64),
    "L4": (96, 65),
    "L5": (128, 65),
}
_L3_LEFT = 64.0
_L3_RIGHT = 65.0


def boundary_x(key: str, y: float) -> float:
    """边界线 key 在逻辑纵坐标 y 处的 x。key: L1/L2/L3L/L3R/L4/L5。"""
    if key == "L3L":
        return _L3_LEFT
    if key == "L3R":
        return _L3_RIGHT
    top_x, bottom_x = _LINES[key]
    return top_x + (bottom_x - top_x) * (y - 1.0) / 63.0


def lane_x(lane: int, y: float) -> Tuple[float, float]:
    """lane 1~4 在纵坐标 y 处的 (left_x, right_x)。"""
    if lane == 1:
        return boundary_x("L1", y), boundary_x("L2", y)
    if lane == 2:
        return boundary_x("L2", y), _L3_LEFT
    if lane == 3:
        return _L3_RIGHT, boundary_x("L4", y)
    return boundary_x("L4", y), boundary_x("L5", y)


def y_for_s(s: float) -> float:
    return 64.0 - 63.0 * s


def _ease_power() -> float:
    """当前曲线的幂次（E(u)=u^p）。"""
    mode = CONFIG.RENDER.NOTE_EASING
    if mode == "LINEAR":
        return 1.0
    if mode == "CUBIC_IN":
        return 3.0
    if mode == "QUARTIC_IN":
        return 4.0
    if mode == "QUINTIC_IN":
        return 5.0
    if mode.startswith("POWER_"):
        try:
            return float(int(mode.split("_")[1]))
        except (ValueError, IndexError):
            pass
    return 2.0  # QUADRATIC_IN（默认）


def _ease(u: float) -> float:
    """下落速度曲线 E(u)。u=0 出现（远）、u=1 判定线（近）。E(0)=0, E(1)=1。"""
    return u ** _ease_power()


def _ease_slope_at_1() -> float:
    """E(u) 在 u=1 的导数（=幂次），用于越过判定线后的线性延续（位置/速度连续）。"""
    return _ease_power()


def s_for_time(target_tick: int, current_tick: int) -> float:
    """目标时间 -> 当前深度 s。target 前 E(u) 加速，target 后线性延续。"""
    spawn_tick = target_tick - ADVANCE_TICK
    u = (current_tick - spawn_tick) / ADVANCE_TICK
    if u <= 0:
        return 0.0
    if u <= 1.0:
        return S_JUDGE * _ease(u)
    # 线性延续：在 target 处位置 s_judge、斜率 E'(1)*s_judge/ADVANCE_TICK 连续
    slope = S_JUDGE * _ease_slope_at_1() / ADVANCE_TICK
    return S_JUDGE + slope * (current_tick - target_tick)


def thickness_px(s: float) -> float:
    """单键视觉厚度（px）：消失点 VANISH_PX -> 判定线 JUDGE_PX 线性插值。"""
    t = min(max(s / S_JUDGE, 0.0), 1.0)
    return CONFIG.RENDER.NOTE_LENGTH_AT_VANISH_PX + (
        CONFIG.RENDER.NOTE_LENGTH_AT_JUDGE_PX - CONFIG.RENDER.NOTE_LENGTH_AT_VANISH_PX
    ) * t


def project_single(lane: int, target_tick: int, current_tick: int) -> List[Point]:
    """单键四边形（判定边为底边，透视梯形）。返回 (bl, br, tr, tl)。

    底边 = 判定边（s 处），顶边 = s - thickness_s 处；两边分别用各自 y 的轨道边界，
    因此顶边更窄、靠近消失点，形成透视梯形。
    """
    s = s_for_time(target_tick, current_tick)
    y = y_for_s(s)
    th_px = thickness_px(s)
    s_top = s - th_px / 63.0
    y_top = y_for_s(s_top)
    left, right = lane_x(lane, y)
    left_top, right_top = lane_x(lane, y_top)
    return [(left, y), (right, y), (right_top, y_top), (left_top, y_top)]


def project_long(lane: int, head_tick: int, tail_tick: int, current_tick: int) -> List[Point]:
    """长键主体四边形。Head 判定边为底边，Tail 判定边为顶边。"""
    s_head = s_for_time(head_tick, current_tick)
    s_tail = s_for_time(tail_tick, current_tick)
    y_head = y_for_s(s_head)
    y_tail = y_for_s(s_tail)
    head_left, head_right = lane_x(lane, y_head)
    tail_left, tail_right = lane_x(lane, y_tail)
    return [
        (head_left, y_head),
        (head_right, y_head),
        (tail_right, y_tail),
        (tail_left, y_tail),
    ]


def boundary_table() -> Dict[str, List[float]]:
    """预计算所有 Y=1..64 的边界（用于绘制静态轨道线）。"""
    keys = ["L1", "L2", "L3L", "L3R", "L4", "L5"]
    table: Dict[str, List[float]] = {k: [] for k in keys}
    for y in range(1, 65):
        for k in keys:
            table[k].append(boundary_x(k, y))
    return table


def draw_lane_lines(fb: Framebuffer) -> None:
    """绘制静态轨道线 L1~L5（与 Note 投影共用 boundary_x）。"""
    for y in range(1, 65):
        fy = float(y)
        for key in ("L1", "L2", "L4", "L5"):
            x = int(round(boundary_x(key, fy)))
            fb.set_pixel(x, y, 1)
        # L3 两像素中心线
        fb.set_pixel(64, y, 1)
        fb.set_pixel(65, y, 1)
