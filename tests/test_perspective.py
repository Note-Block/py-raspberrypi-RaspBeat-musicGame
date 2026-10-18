"""Milestone 12 测试：透视几何。"""
import math

from config import CONFIG, ms_to_tick
from render import perspective as P
from render.framebuffer import Framebuffer


def test_boundary_anchors():
    # Y=1
    assert P.boundary_x("L1", 1) == 1
    assert P.boundary_x("L2", 1) == 33
    assert P.boundary_x("L3L", 1) == 64
    assert P.boundary_x("L3R", 1) == 65
    assert P.boundary_x("L4", 1) == 96
    assert P.boundary_x("L5", 1) == 128
    # Y=64
    assert P.boundary_x("L1", 64) == 64
    assert P.boundary_x("L2", 64) == 64
    assert P.boundary_x("L4", 64) == 65
    assert P.boundary_x("L5", 64) == 65


def test_boundary_y10():
    assert P.boundary_x("L1", 10) == 10
    assert abs(P.boundary_x("L2", 10) - (33 + 31 * 9 / 63)) < 1e-9
    assert abs(P.boundary_x("L4", 10) - (96 - 31 * 9 / 63)) < 1e-9
    assert P.boundary_x("L5", 10) == 119


def test_s_to_y():
    assert abs(P.y_for_s(0) - 64) < 1e-9
    assert abs(P.y_for_s(P.S_JUDGE) - 10) < 1e-9
    assert abs(P.y_for_s(1.0) - 1) < 1e-9


def test_s_for_time_target_and_spawn():
    target = ms_to_tick(2000)
    spawn = target - ms_to_tick(CONFIG.TIMING.NOTE_ADVANCE_MS)
    assert abs(P.s_for_time(target, spawn)) < 1e-9        # spawn -> s=0
    assert abs(P.s_for_time(target, target) - P.S_JUDGE) < 1e-9  # target -> s_judge
    # 越过 target 后继续下落（LOST 连续离屏）
    later = target + ms_to_tick(300)
    assert P.s_for_time(target, later) > P.S_JUDGE


def test_lane_x_within_screen():
    for y in [1, 10, 32, 64]:
        for lane in range(1, 5):
            left, right = P.lane_x(lane, y)
            assert 1 <= left <= right <= 128, f"lane {lane} y {y}: {left},{right}"


def test_project_single_at_target():
    target = ms_to_tick(2000)
    quad = P.project_single(1, target, target)
    (bl, br, tr, tl) = quad
    # 判定边严格 Y=10
    assert abs(bl[1] - 10) < 1e-6 and abs(br[1] - 10) < 1e-6
    left, right = P.lane_x(1, 10)
    assert abs(bl[0] - left) < 1e-6
    assert abs(br[0] - right) < 1e-6
    # 厚度 4px（消失点 1px -> 判定线 4px）
    assert abs(tl[1] - 14) < 1e-6


def test_project_single_at_spawn():
    target = ms_to_tick(2000)
    spawn = target - ms_to_tick(CONFIG.TIMING.NOTE_ADVANCE_MS)
    quad = P.project_single(1, target, spawn)
    bl = quad[0]
    assert abs(bl[1] - 64) < 1e-6  # 消失点在屏幕顶


def test_project_long_order():
    head = ms_to_tick(2000)
    tail = ms_to_tick(2500)
    t = ms_to_tick(2000)
    quad = P.project_long(2, head, tail, t)
    (head_bl, head_br, tail_tr, tail_tl) = quad
    # Tail 判定边（顶边）在 Head（底边）之上（y 更大）
    assert tail_tl[1] > head_bl[1]


def test_draw_lane_lines():
    fb = Framebuffer()
    P.draw_lane_lines(fb)
    # 中心线两像素存在
    assert fb.get_pixel(64, 32) == 1
    assert fb.get_pixel(65, 32) == 1
    # L1 对角线在 y=20 处 x=20
    assert fb.get_pixel(20, 20) == 1
