#!/usr/bin/env python3
"""屏幕刷新率直观测试：一个左右移动的方块，碰到屏幕边界反弹。

观察要点：方块移动是否平滑、无残影、无拖尾；移动速度即实际刷新率。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from render.framebuffer import Framebuffer  # noqa: E402
from render.primitives import rect, rect_frame  # noqa: E402


def main() -> int:
    from hardware.display_i2c import I2cDisplay

    display = I2cDisplay()
    display.init()
    fb = Framebuffer()

    size = 16
    step = 2          # 每帧移动 2 像素
    x = 1
    dx = step
    y = 24            # 方块左下角 y

    print("方块左右移动反弹中，Ctrl+C 退出")
    try:
        while True:
            fb.clear()
            rect_frame(fb, 1, 1, 128, 64, 1)   # 屏幕边框参考
            rect(fb, x, y, x + size - 1, y + size - 1, 1)
            display.write(fb)

            x += dx
            if x + size - 1 >= 128:
                x = 128 - size + 1
                dx = -step
            elif x <= 1:
                x = 1
                dx = step
    except KeyboardInterrupt:
        print("已退出")
    finally:
        display.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
