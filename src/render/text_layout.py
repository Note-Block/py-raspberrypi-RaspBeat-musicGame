"""文本布局：字符宽、1px 间隔、槽位截断、左下/右上锚点、90° 旋转。"""
from __future__ import annotations

from config import CONFIG
from .font import Font
from .framebuffer import Framebuffer, H, W
from .image import Bitmap, WHITE, blit

SPACING = CONFIG.FONTS.GLYPH_SPACING_PX


def measure_text(text: str, font: Font) -> int:
    if not text:
        return 0
    return len(text) * font.width + (len(text) - 1) * SPACING


def render_text_bitmap(text: str, font: Font) -> Bitmap:
    """把文本渲染成一张 3 态位图（白字、透明背景）。"""
    w = measure_text(text, font)
    bmp = Bitmap.blank(max(w, 1), font.height)
    for i, ch in enumerate(text):
        g = font.glyph(ch)
        if g is None:
            continue
        ox = i * (font.width + SPACING)
        for gy in range(g.height):
            for gx in range(g.width):
                if g.get(gx, gy) == WHITE:
                    bmp.set(ox + gx, gy, WHITE)
    return bmp


def draw_text(fb: Framebuffer, text: str, font: Font, x: int, y: int) -> None:
    """左下角锚点：文本左下角位于 (x,y)。"""
    for i, ch in enumerate(text):
        g = font.glyph(ch)
        if g is not None:
            blit(fb, g, x + i * (font.width + SPACING), y)


def top_right_ref(rx: int, ry: int):
    """把“距右上角偏移”换算为绝对逻辑坐标（元素右上角）。"""
    return W - rx, H - ry


def draw_text_top_right(fb: Framebuffer, text: str, font: Font, x: int, y: int) -> None:
    """右上角锚点：文本右上角位于 (x,y)，向左、向下延伸。"""
    if not text:
        return
    w = measure_text(text, font)
    left = x - w + 1
    bottom = y - font.height + 1
    draw_text(fb, text, font, left, bottom)


def draw_text_rotated_cw(fb: Framebuffer, text: str, font: Font, x: int, y: int) -> None:
    """顺时针旋转 90° 的文本，旋转后的左下角位于 (x,y)。"""
    bmp = render_text_bitmap(text, font)
    rotated = bmp.rotated_cw()
    blit(fb, rotated, x, y)


def draw_text_rotated_cw_top_left(fb: Framebuffer, text: str, font: Font, x: int, y: int) -> None:
    """顺时针旋转 90° 的文本，旋转后的左上角位于 (x,y)。"""
    bmp = render_text_bitmap(text, font)
    rotated = bmp.rotated_cw()
    # blit 以左下角为锚点；左上角 y = blit_y + height - 1
    blit(fb, rotated, x, y - rotated.height + 1)
