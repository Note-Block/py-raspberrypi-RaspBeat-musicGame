"""入口：组合所有模块，启动游戏。"""
from __future__ import annotations

import argparse
import sys
import time

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

from core.runtime import Runtime  # noqa: E402
from hardware.display_i2c import Display, FakeDisplay, I2cDisplay  # noqa: E402
from hardware.fpga_link import FakeFpgaLink, SpiFpgaLink  # noqa: E402


def parse_args(argv):
    parser = argparse.ArgumentParser(description="RaspBeat 4K music game")
    parser.add_argument("--mock", action="store_true", default=None,
                        help="使用 Fake FPGA/Display（无硬件开发）")
    parser.add_argument("--real", action="store_true", help="使用真实硬件（Pi）")
    return parser.parse_args(argv)


def build_hardware(use_mock: bool):
    if use_mock:
        return FakeFpgaLink(), FakeDisplay()
    return SpiFpgaLink(), I2cDisplay()


def main(argv=None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    use_mock = args.mock if args.mock is not None else (not args.real)

    fpga, display = build_hardware(use_mock)
    runtime = Runtime(fpga, display, sync_load=False)
    try:
        runtime.boot()
        if use_mock:
            # 无硬件时只跑一帧自检后退出（真实输入由测试注入）
            runtime.step(int(time.monotonic() * 1000))
            return 0
        while not runtime.shutdown:
            runtime.step(int(time.monotonic() * 1000))
            time.sleep(0.005)
    finally:
        runtime.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
