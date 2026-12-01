"""模拟显示：把 128×64 单色帧缓冲放大到 pygame 窗口（默认 1024×512）。

- 不依赖 numpy：256 项查表把 1bpp 展开成 1 字节/像素，写入与 8bit 调色板表面共享的
  bytearray（pygame.image.frombuffer 与缓冲区共享内存），再整数倍放大。
- 只在帧内容变化时才重绘与 flip，静态界面下几乎不占 CPU（把时间让给输入轮询）。
- 窗口尺寸 = 128×64 × CONFIG.SIM.SCALE。
"""
from __future__ import annotations

from typing import Optional

from config import CONFIG
from hardware.display_i2c import Display
from render.framebuffer import Framebuffer

_FB_W = CONFIG.RENDER.FRAMEBUFFER_W
_FB_H = CONFIG.RENDER.FRAMEBUFFER_H

# 1 字节（8 个水平像素，bit7 最左）-> 8 个灰度字节
_EXPAND = [bytes(255 if (b >> (7 - i)) & 1 else 0 for i in range(8)) for b in range(256)]
_GRAY_PALETTE = [(i, i, i) for i in range(256)]


class PygameDisplay(Display):
    """pygame 窗口显示（仅模拟模式使用）。"""

    def __init__(self) -> None:
        self.scale = max(1, int(CONFIG.SIM.SCALE))
        self.size = (_FB_W * self.scale, _FB_H * self.scale)
        self._screen = None
        self._buf = None
        self._small = None
        self._big = None
        self._last = None

    def init(self) -> None:
        import pygame

        pygame.display.init()
        flags = pygame.DOUBLEBUF if CONFIG.SIM.VSYNC else 0
        self._screen = pygame.display.set_mode(self.size, flags)
        pygame.display.set_caption("RaspBeat - Simulate: This is just a test, not an actual game.")

        self._buf = bytearray(_FB_W * _FB_H)
        self._small = pygame.image.frombuffer(self._buf, (_FB_W, _FB_H), "P")
        self._small.set_palette(_GRAY_PALETTE)
        if self.scale > 1:
            self._big = pygame.Surface(self.size, depth=8)
            self._big.set_palette(_GRAY_PALETTE)
        self._screen.fill((0, 0, 0))
        pygame.display.flip()
        self._last = None

    def write(self, fb: Framebuffer) -> None:
        if self._screen is None:
            return
        data = fb.to_bytes()
        if data == self._last:          # 画面没变：不重绘、不 flip
            return
        self._last = data
        try:
            import pygame

            buf = self._buf
            off = 0
            for b in data:              # 1024 次切片赋值，约 0.1ms
                buf[off:off + 8] = _EXPAND[b]
                off += 8
            if self.scale == 1:
                self._screen.blit(self._small, (0, 0))
            else:
                try:
                    pygame.transform.scale(self._small, self.size, self._big)
                    self._screen.blit(self._big, (0, 0))
                except ValueError:      # 某些 SDL 后端格式不匹配：退回新建表面
                    big = pygame.transform.scale(self._small, self.size)
                    self._screen.blit(big, (0, 0))
            pygame.display.flip()
        except Exception:      # noqa: BLE001  窗口已被关闭等：忽略，由主循环退出
            pass

    def close(self) -> None:
        self._screen = None
        self._small = None
        self._big = None
        self._buf = None
