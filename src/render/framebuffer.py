"""128×64 1-bit framebuffer。

逻辑坐标：1-based，左下角 (1,1)，右上角 (128,64)。
framebuffer 坐标：0-based，左上角 (0,0)。

坐标转换只允许发生在此模块：
    framebuffer_x = x - 1
    framebuffer_y = 64 - y
"""
from __future__ import annotations

from config import CONFIG

W = CONFIG.RENDER.FRAMEBUFFER_W
H = CONFIG.RENDER.FRAMEBUFFER_H
BUF_SIZE = (W * H) // 8


def logical_to_fb(x: int, y: int):
    return x - 1, H - y


class Framebuffer:
    def __init__(self) -> None:
        self._buf = bytearray(BUF_SIZE)

    def clear(self, value: int = 0) -> None:
        fill = 0xFF if value else 0x00
        self._buf[:] = bytes([fill]) * BUF_SIZE

    # ---- 逻辑坐标接口（1-based 左下角） ----

    def set_pixel(self, x: int, y: int, value: int) -> None:
        if x < 1 or x > W or y < 1 or y > H:
            return
        self._set_fb(x - 1, H - y, value)

    def get_pixel(self, x: int, y: int) -> int:
        if x < 1 or x > W or y < 1 or y > H:
            return 0
        return self._get_fb(x - 1, H - y)

    # ---- framebuffer 坐标接口（0-based 左上角，供内部快速操作） ----

    def _set_fb(self, fx: int, fy: int, value: int) -> None:
        idx = fy * W + fx
        byte_idx = idx >> 3
        bit = 7 - (idx & 7)
        if value:
            self._buf[byte_idx] |= (1 << bit)
        else:
            self._buf[byte_idx] &= ~(1 << bit)

    def _get_fb(self, fx: int, fy: int) -> int:
        idx = fy * W + fx
        byte_idx = idx >> 3
        bit = 7 - (idx & 7)
        return (self._buf[byte_idx] >> bit) & 1

    def set_pixel_fb(self, fx: int, fy: int, value: int) -> None:
        if 0 <= fx < W and 0 <= fy < H:
            self._set_fb(fx, fy, value)

    def get_pixel_fb(self, fx: int, fy: int) -> int:
        if 0 <= fx < W and 0 <= fy < H:
            return self._get_fb(fx, fy)
        return 0

    def to_bytes(self) -> bytes:
        return bytes(self._buf)

    def copy(self) -> "Framebuffer":
        new = Framebuffer()
        new._buf[:] = self._buf
        return new

    def swap(self, other: "Framebuffer") -> None:
        """原子交换两个 framebuffer 内容（不复制）。"""
        self._buf, other._buf = other._buf, self._buf
