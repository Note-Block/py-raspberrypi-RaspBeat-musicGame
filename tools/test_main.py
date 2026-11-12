#!/usr/bin/env python3
"""正式入口的测试副本：加载 → 标题 → 歌曲菜单 → 关卡（真实硬件）。

正式入口是仓库根目录的 main.py（逻辑相同，另有终端日志）；
本文件保留给开发时从 tools/ 目录快速启动测试。

用法：
    python3 tools/test_main.py               # 真实按键，血量归零会死
    python3 tools/test_main.py -play A       # 全 PURE 自动演奏
    python3 tools/test_main.py -play B       # 模拟人（±80ms 随机偏移）
    python3 tools/test_main.py -play C       # 真实按键，不死
    python3 tools/test_main.py -play NONE    # 真实按键，会死（默认）

参数：
    -play A|B|C|NONE   游玩模式（默认 NONE）
    -S                  关卡内静音（不影响标题/菜单/结算音乐）
    -SS                 仅结算界面静音
    -MS                 标题音乐 + 菜单预览音乐静音

操作：
    标题：任意键进入菜单
    菜单：K1 上 / K4 下，K2·K3 确认进入关卡，K5 按住 200ms 退出确认
    退出确认：K5 返回菜单，K1~K4 退出程序
    关卡内：K5 按住暂停
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from core.runtime import Runtime  # noqa: E402
from hardware.display_i2c import I2cDisplay  # noqa: E402
from hardware.fpga_link import SpiFpgaLink  # noqa: E402
from storage.grade_store import GradeStore  # noqa: E402

PLAY_MODES = {
    "A": "AutoPlay",
    "B": "Simulated Player",
    "C": "No Death",
    "NONE": "Normal",
}
JITTER_MS = {"A": 0, "B": 80, "C": 0, "NONE": 0}


def parse_args(argv):
    silence = False
    score_silence = False
    menu_silence = False
    play_mode = "NONE"
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-S", "-Silence", "--silence"):
            silence = True
        elif a in ("-SS", "--scoreSilence"):
            score_silence = True
        elif a in ("-MS", "--menuSilence", "--menusilence"):
            menu_silence = True
        elif a == "-play" and i + 1 < len(argv):
            play_mode = argv[i + 1].upper()
            i += 1
        i += 1
    return play_mode, silence, score_silence, menu_silence


def main(argv) -> int:
    play_mode, silence, score_silence, menu_silence = parse_args(argv)
    if play_mode not in PLAY_MODES:
        print(f"Unknown -play mode {play_mode}. A/B/C/NONE")
        return 2

    fpga = SpiFpgaLink()
    display = I2cDisplay()
    display.init()

    rt = Runtime(
        fpga, display, grade_store=GradeStore(),
        autoplay=play_mode in ("A", "B"),
        autoplay_jitter_ms=JITTER_MS[play_mode],
        level_mute=silence,
        invincible=play_mode in ("A", "B", "C"),
        title_menu_mute=menu_silence,
        sync_load=False,
    )
    if score_silence:
        rt.result_music.mute = True

    mode = PLAY_MODES[play_mode] + ("Level silence" if silence else "")
    print(f"Starting: {mode}"
          + (" Title and Menu silence" if menu_silence else "")
          + (" Result silence" if score_silence else ""))
    print("Press any key on title screen to enter menu; K1 up / K4 down / K2·K3 confirm / K5 hold for 200ms to exit")

    rt.boot()

    try:
        while not rt.shutdown:
            rt.step(int(time.monotonic() * 1000))
            time.sleep(0.005)
    except KeyboardInterrupt:
        print("\nExiting...")
    finally:
        rt.close()

    print("Done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
