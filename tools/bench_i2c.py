#!/usr/bin/env python3
"""测量 I2C 整帧 write 耗时（评估闪烁刷新率）。"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from hardware.display_i2c import I2cDisplay  # noqa: E402
from render.framebuffer import Framebuffer  # noqa: E402


def main():
    display = I2cDisplay()
    display.init()
    fb = Framebuffer()
    # 画满屏内容
    for y in range(1, 65):
        for x in range(1, 129):
            fb.set_pixel(x, y, 1 if (x + y) % 2 == 0 else 0)

    N = 50
    t0 = time.perf_counter()
    for _ in range(N):
        display.write(fb)
    dt = time.perf_counter() - t0
    print(f"整帧 write 平均耗时: {dt / N * 1000:.1f} ms  (共 {N} 帧 / {dt*1000:.0f} ms)")
    display.close()


if __name__ == "__main__":
    main()
