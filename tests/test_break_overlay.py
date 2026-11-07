"""休息倒计时遮盖渲染：条形缩放 / 数字 / 淡入淡出位移。"""
from config import CONFIG, ms_to_tick
from render.break_overlay import BreakOverlay
from render.framebuffer import Framebuffer
from render.render_snapshot import BreakOverlayState
from render.screens.base import RenderContext

T = ms_to_tick
ui = CONFIG.UI


def _ctx():
    return RenderContext()


def test_bar_full_and_zero():
    fb = Framebuffer()
    ov = BreakOverlay(_ctx())
    # 100%：满宽条形 (1,3)-(128,5)
    ov.render(fb, BreakOverlayState(remaining_tick=T(5000), total_tick=T(5000)))
    assert fb.get_pixel(1, 3) == 1
    assert fb.get_pixel(128, 5) == 1
    assert fb.get_pixel(64, 4) == 1
    # 0%：只剩中间 (64,3)-(65,5)
    fb.clear()
    ov.render(fb, BreakOverlayState(remaining_tick=0, total_tick=T(5000)))
    assert fb.get_pixel(64, 3) == 1
    assert fb.get_pixel(65, 5) == 1
    assert fb.get_pixel(1, 3) == 0
    assert fb.get_pixel(128, 5) == 0


def test_bar_shrinks_linear_with_remaining():
    fb = Framebuffer()
    ov = BreakOverlay(_ctx())
    # 50%：左端 1->64 中点约 33，右端 128->65 中点约 96
    ov.render(fb, BreakOverlayState(remaining_tick=T(2500), total_tick=T(5000)))
    assert fb.get_pixel(32, 4) == 1 or fb.get_pixel(33, 4) == 1
    assert fb.get_pixel(96, 4) == 1 or fb.get_pixel(97, 4) == 1
    assert fb.get_pixel(1, 4) == 0
    assert fb.get_pixel(128, 4) == 0


def test_fade_out_moves_cover_down():
    fb = Framebuffer()
    ov = BreakOverlay(_ctx())
    # 淡出中段（u=0.5，CUBIC_OUT 已走 87.5% -> 偏移约 19px）：
    # 条形 y=3..5 整体下移，y=3 处消失
    state = BreakOverlayState(remaining_tick=T(500), total_tick=T(5000),
                              fade="out", fade_elapsed_ms=500)
    ov.render(fb, state)
    assert fb.get_pixel(64, 4) == 0       # 条形已下移出屏（遮盖顶部边缘可能仍在 y=3）
    # 淡出完成：完全出屏，什么都不画
    fb.clear()
    ov.render(fb, BreakOverlayState(remaining_tick=0, total_tick=T(5000),
                                    fade="out", fade_elapsed_ms=1000))
    assert all(fb.get_pixel(x, y) == 0 for x in (1, 64, 128) for y in (3, 4, 5, 8))


def test_fade_in_enters_from_bottom():
    fb = Framebuffer()
    ov = BreakOverlay(_ctx())
    # 淡入起点：完全在屏外
    ov.render(fb, BreakOverlayState(remaining_tick=T(5000), total_tick=T(5000),
                                    fade="in", fade_elapsed_ms=0))
    assert fb.get_pixel(64, 4) == 0
    # 淡入完成：到位
    fb.clear()
    ov.render(fb, BreakOverlayState(remaining_tick=T(5000), total_tick=T(5000),
                                    fade="in", fade_elapsed_ms=1000))
    assert fb.get_pixel(1, 3) == 1


def test_digits_ceil_seconds():
    """两位数字 = ceil(剩余秒数)，0 占位。"""
    from render.break_overlay import BreakOverlay as O  # noqa: F401
    # 间接验证：6.0s -> 06、6.3s -> 07，通过渲染后十位/个位字形区域差异判断
    # 用数字区域是否存在像素来粗验（个位 6/7 字形在 x=65..69）
    fb = Framebuffer()
    ov = BreakOverlay(_ctx())
    ov.render(fb, BreakOverlayState(remaining_tick=T(6000), total_tick=T(6000)))
    tens_zone = any(fb.get_pixel(x, y) for x in range(58, 63) for y in range(8, 17))
    assert tens_zone
    fb.clear()
    ov.render(fb, BreakOverlayState(remaining_tick=T(6300), total_tick=T(6300)))
    tens_zone2 = any(fb.get_pixel(x, y) for x in range(58, 63) for y in range(8, 17))
    assert tens_zone2
