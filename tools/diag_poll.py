#!/usr/bin/env python3
"""poll 诊断：运行 5 秒，持续读时间状态并记录异常，期间请同时按 3+ 键制造事件洪流。

输出：
- 每次 poll 的 game_tick；异常（game_tick==0 或回退）会打印 !!! 标记。
- 结束时统计异常帧数，并 dump 最后一段原始接收流（hex）供分析。
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from hardware.fpga_link import SpiFpgaLink  # noqa: E402


def main() -> int:
    link = SpiFpgaLink()
    print("ping:", link.ping())
    print("运行 5 秒，请连续同时按 K1~K4 制造事件洪流（静音诊断，无蜂鸣器）...")

    t0 = time.monotonic()
    last_sys = 0
    anomalies = 0
    samples = 0
    raw_dump = b""
    while time.monotonic() - t0 < 5.0:
        events, status = link.poll()
        samples += 1
        raw_dump = (raw_dump + link._rx)[-256:]  # 保留最近 256 字节
        # system_tick 单调递增；回退/为 0 说明未拿到新状态（注意：未 start_game 时
        # game_tick 恒 0 属正常，不能作为异常依据）
        bad = (status.system_tick == 0 or status.system_tick < last_sys)
        if bad:
            anomalies += 1
            print(f"!!! t={time.monotonic()-t0:.3f}s game_tick={status.game_tick} "
                  f"system_tick={status.system_tick} (前值 {last_sys}) events={len(events)}")
        last_sys = status.system_tick

    print(f"统计：{samples} 次 poll，异常 {anomalies} 次")
    if anomalies:
        print("原始流 dump（最近 256 字节 hex）：")
        print(raw_dump.hex())
    else:
        print("无异常")
    link.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
