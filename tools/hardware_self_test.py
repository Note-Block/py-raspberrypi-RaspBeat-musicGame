"""硬件自检：FPGA PING + System Time + I2C 屏幕显示。在 Raspberry Pi 上运行。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from config import CONFIG
from hardware.display_i2c import I2cDisplay
from hardware.fpga_link import SpiFpgaLink
from render.framebuffer import Framebuffer
from render.primitives import fill_rect_checker, rect


def test_fpga():
    print("=== FPGA PING ===")
    fpga = SpiFpgaLink()
    ok = fpga.ping()
    print("PING:", "OK" if ok else "FAIL")
    if ok:
        t1 = fpga.sync_time()
        time.sleep(0.05)
        t2 = fpga.sync_time()
        print(f"System Time t1={t1} t2={t2} delta={t2 - t1} (应约 500)")
    fpga.close()
    return ok


def test_display():
    print("=== Display (I2C 0x%02X) ===" % CONFIG.HARDWARE.DISPLAY_I2C_ADDRESS)
    disp = I2cDisplay()
    disp.init()
    fb = Framebuffer()
    fill_rect_checker(fb, 1, 1, 128, 64)   # 棋盘
    rect(fb, 1, 1, 128, 64, 1)             # 外框
    rect(fb, 20, 20, 108, 44, 1)           # 中心框
    disp.write(fb)
    print("Display: 已写入棋盘+框图案，请观察屏幕")
    disp.close()


if __name__ == "__main__":
    fpga_ok = test_fpga()
    test_display()
    print("RESULT:", "FPGA_OK" if fpga_ok else "FPGA_FAIL")
