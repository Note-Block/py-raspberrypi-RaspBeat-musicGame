#!/usr/bin/env python3
"""测量单页局部刷新耗时（评估闪烁刷新率）。"""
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

    N = 200
    t0 = time.perf_counter()
    for _ in range(N):
        display.write_pages(fb, [6])
    dt = time.perf_counter() - t0
    print(f"单页(页6)刷新平均耗时: {dt / N * 1000:.2f} ms")
    display.close()


if __name__ == "__main__":
    main()
