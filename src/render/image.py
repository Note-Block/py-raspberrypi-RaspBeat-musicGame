"""1-bit 位图与 PNG 加载/缩放/blit。"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from .framebuffer import Framebuffer, H, W


class Bitmap:
    """1-bit 位图，0-based 左上角，row-major。"""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self._bits = bytearray(width * height)

    def get(self, x: int, y: int) -> int:
        if 0 <= x < self.width and 0 <= y < self.height:
            return self._bits[y * self.width + x]
        return 0

    def set(self, x: int, y: int, value: int) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self._bits[y * self.width + x] = 1 if value else 0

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
    """加载 PNG 并转为 1-bit（非零像素 -> 白=1）。"""
    with Image.open(path) as im:
        gray = im.convert("L")
        w, h = gray.size
        bmp = Bitmap(w, h)
        px = list(gray.getdata())
        for y in range(h):
            row = y * w
            for x in range(w):
                if px[row + x] > 0:
                    bmp.set(x, y, 1)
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


def blit(fb: Framebuffer, bmp: Bitmap, x: int, y: int, transparent: bool = True) -> None:
    """把位图左下角放到逻辑坐标 (x,y)。

    transparent=True：只画白色像素（1），黑色像素当作透明（字体/图标）。
    transparent=False：黑白都画（封面等不透明图）。
    """
    for py in range(bmp.height):
        ly = y + (bmp.height - 1 - py)
        if ly < 1 or ly > H:
            continue
        for px in range(bmp.width):
            lx = x + px
            if lx < 1 or lx > W:
                continue
            v = bmp.get(px, py)
            if transparent and not v:
                continue
            fb.set_pixel(lx, ly, v)
