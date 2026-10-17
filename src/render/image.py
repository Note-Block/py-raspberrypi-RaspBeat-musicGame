"""3 态位图（透明/黑/白）与 PNG 加载/缩放/blit。"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from .framebuffer import Framebuffer, H, W

# 像素三态
TRANSPARENT = 0
BLACK = 1
WHITE = 2


class Bitmap:
    """3 态位图，0-based 左上角，row-major。像素值 TRANSPARENT/BLACK/WHITE。"""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self._px = bytearray(width * height)

    def get(self, x: int, y: int) -> int:
        if 0 <= x < self.width and 0 <= y < self.height:
            return self._px[y * self.width + x]
        return TRANSPARENT

    def set(self, x: int, y: int, value: int) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self._px[y * self.width + x] = value

    @classmethod
    def blank(cls, width: int, height: int) -> "Bitmap":
        return cls(width, height)

    def rotated_cw(self) -> "Bitmap":
        """顺时针旋转 90°。"""
        out = Bitmap(self.height, self.width)
        for y in range(self.height):
            for x in range(self.width):
                out.set(self.height - 1 - y, x, self.get(x, y))
        return out


def load_bitmap(path: Path) -> Bitmap:
    """加载 PNG：alpha<128 为透明；否则亮度>=128 为白、<128 为黑。"""
    with Image.open(path) as im:
        rgba = im.convert("RGBA")
        w, h = rgba.size
        bmp = Bitmap(w, h)
        for i, (r, g, b, a) in enumerate(rgba.getdata()):
            if a < 128:
                continue  # 透明
            lum = (r * 299 + g * 587 + b * 114) // 1000
            bmp._px[i] = WHITE if lum >= 128 else BLACK
        return bmp


def nearest_scale(src: Bitmap, new_w: int, new_h: int) -> Bitmap:
    """最近邻（硬边缘）缩放。"""
    out = Bitmap(new_w, new_h)
    for y in range(new_h):
        sy = min(int(y * src.height / new_h), src.height - 1)
        for x in range(new_w):
            sx = min(int(x * src.width / new_w), src.width - 1)
            out.set(x, y, src.get(sx, sy))
    return out


def blit(fb: Framebuffer, bmp: Bitmap, x: int, y: int) -> None:
    """把位图左下角放到逻辑坐标 (x,y)。透明像素不画，黑画 0，白画 1。"""
    for py in range(bmp.height):
        ly = y + (bmp.height - 1 - py)
        if ly < 1 or ly > H:
            continue
        for px in range(bmp.width):
            lx = x + px
            if lx < 1 or lx > W:
                continue
            v = bmp.get(px, py)
            if v == TRANSPARENT:
                continue
            fb.set_pixel(lx, ly, 1 if v == WHITE else 0)
