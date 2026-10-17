"""Milestone 10 测试：framebuffer / primitives / image / marquee。"""
from pathlib import Path

from render.framebuffer import Framebuffer, logical_to_fb
from render.image import TRANSPARENT, WHITE, Bitmap, blit, nearest_scale
from render.marquee import Marquee
from render.primitives import fill_polygon, fill_rect_checker, line, rect


def test_logical_to_fb():
    assert logical_to_fb(1, 1) == (0, 63)
    assert logical_to_fb(128, 64) == (127, 0)
    assert logical_to_fb(10, 10) == (9, 54)


def test_framebuffer_set_get():
    fb = Framebuffer()
    fb.set_pixel(1, 1, 1)
    assert fb.get_pixel(1, 1) == 1
    assert fb.get_pixel_fb(0, 63) == 1
    assert fb.get_pixel(2, 2) == 0
    fb.clear()
    assert fb.get_pixel(1, 1) == 0


def test_framebuffer_out_of_bounds_ignored():
    fb = Framebuffer()
    fb.set_pixel(0, 0, 1)
    fb.set_pixel(129, 65, 1)
    assert len(fb.to_bytes()) == 1024


def test_rect_and_checker():
    fb = Framebuffer()
    rect(fb, 1, 1, 4, 2, 1)
    assert fb.get_pixel(1, 1) == 1
    assert fb.get_pixel(4, 2) == 1
    assert fb.get_pixel(5, 2) == 0
    fb.clear()
    fill_rect_checker(fb, 1, 1, 4, 4)
    # (1,1) 和 (3,3)：x+y 偶 -> 白
    assert fb.get_pixel(1, 1) == 1
    assert fb.get_pixel(1, 2) == 0  # 1+2 奇 -> 黑
    assert fb.get_pixel(2, 2) == 1  # 2+2 偶 -> 白


def test_line():
    fb = Framebuffer()
    line(fb, 1, 1, 5, 5, 1)
    assert fb.get_pixel(1, 1) == 1
    assert fb.get_pixel(5, 5) == 1
    assert fb.get_pixel(3, 3) == 1


def test_fill_polygon_quad():
    fb = Framebuffer()
    fill_polygon(fb, [(10, 10), (20, 10), (20, 20), (10, 20)], 1)
    assert fb.get_pixel(15, 15) == 1
    assert fb.get_pixel(9, 15) == 0


def test_nearest_scale():
    src = Bitmap(2, 2)
    src.set(0, 0, WHITE)
    out = nearest_scale(src, 4, 4)
    assert out.width == 4 and out.height == 4
    # 最近邻：每个源像素放大成 2x2
    assert out.get(0, 0) == WHITE and out.get(1, 0) == WHITE and out.get(0, 1) == WHITE and out.get(1, 1) == WHITE
    assert out.get(2, 0) == TRANSPARENT


def test_blit_bottom_left_anchor():
    fb = Framebuffer()
    bmp = Bitmap(2, 3)
    for y in range(3):
        for x in range(2):
            bmp.set(x, y, WHITE)
    blit(fb, bmp, 1, 1)
    # 位图左下角 (0,2) 对应逻辑 (1,1)
    assert fb.get_pixel(1, 1) == 1
    assert fb.get_pixel(2, 3) == 1  # 右上角
    assert fb.get_pixel(3, 3) == 0


def test_marquee_short_text_no_scroll():
    m = Marquee("HI", 5)
    assert not m.scrolls
    assert m.offset(9999) == 0
    assert m.visible(0) == "HI"


def test_marquee_timing():
    m = Marquee("HELLO", 3)
    assert m.scrolls
    assert m.offset(0) == 0
    assert m.offset(999) == 0
    assert m.offset(1000) == 1
    assert m.offset(1499) == 1
    assert m.offset(1500) == 2
    assert m.offset(2000) == 3
