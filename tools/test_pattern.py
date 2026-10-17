#!/usr/bin/env python3
"""屏幕方向测试图案：判断 SSD1306 显示是否有上下/左右镜像。

图案（128x64，逻辑坐标左下角为原点）：
- 屏幕四角各画一个 8x8 实心方块：应看到 4 个角都有方块
- 中心画十字（水平线 y=32、垂直线 x=64）
- 左上角方块比其他三个"更特殊"：在 (100..127, 40..63) 画一个更大的实心块（16x16）
  逻辑左上角 = 物理右上角（若方向正确）

跑完后看屏幕：
- 若大方块出现在【物理右上角】 → 方向完全正确
- 若大方块出现在【物理左上角】 → 上下颠倒（改 COM scan）
- 若大方块出现在【物理右下角】 → 左右镜像（改 segment remap）
- 若大方块出现在【物理左下角】 → 上下+左右都反
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from config import CONFIG  # noqa: E402
from render.framebuffer import Framebuffer  # noqa: E402
from render.primitives import line, rect, rect_frame  # noqa: E402


def main() -> int:
    from hardware.display_i2c import I2cDisplay

    display = I2cDisplay()
    display.init()
    fb = Framebuffer()

    # 1) 四角 8x8 方块
    for x0, y0 in ((1, 1), (121, 1), (1, 57), (121, 57)):
        rect(fb, x0, y0, x0 + 7, y0 + 7, 1)
    # 2) 中心十字
    line(fb, 1, 32, 128, 32, 1)
    line(fb, 64, 1, 64, 64, 1)
    # 3) 特殊大方块（16x16）：逻辑左上角 (100..127, 40..63) -> 物理右上角（方向正确时）
    rect(fb, 100, 40, 127, 63, 1)
    # 4) 边框
    rect_frame(fb, 1, 1, 128, 64, 1)

    display.write(fb)
    print("已写入测试图案。请观察屏幕方向。")
    print("方向正确时：大方块在【物理右上角】，四角均有 8x8 小方块。")
    time.sleep(0.2)
    display.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
