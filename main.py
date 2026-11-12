#!/usr/bin/env python3
"""RaspBeat 正式入口（树莓派 + FPGA + I2C 屏）：加载 → 标题 → 歌曲菜单 → 关卡。

用法：
    python3 main.py               # 真实按键，血量归零会死（默认 NONE）
    python3 main.py -play A       # 全 PURE 自动演奏
    python3 main.py -play B       # 模拟人（±80ms 随机偏移）
    python3 main.py -play C       # 真实按键，不死
    python3 main.py -play NONE    # 真实按键，会死（默认）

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

日志：终端输出 DEBUG 及以上级别（加载/菜单/判定等全过程，见 src/game_log.py，
格式与颜色见 src/logging_utils.py）。
"""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from logging_utils import get_logger, setup_logging  # noqa: E402

setup_logging(logging.DEBUG)   # 运行日志全量输出（debug 起）
log = get_logger("main")

import game_log  # noqa: E402

from core.runtime import Runtime  # noqa: E402
from hardware.display_i2c import I2cDisplay  # noqa: E402
from hardware.fpga_link import SpiFpgaLink  # noqa: E402
from storage.grade_store import GradeStore  # noqa: E402

FRAME_BUDGET_MS = 10.0     # 单帧预算：step 超过它视为丢帧（告警）
DROP_WARN_COOLDOWN_MS = 1000

PLAY_MODES = {
    "A": "全 PURE 自动演奏",
    "B": "模拟人（随机偏移）",
    "C": "真实按键·不死",
    "NONE": "真实按键·会死",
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


def main(argv=None) -> int:
    play_mode, silence, score_silence, menu_silence = parse_args(
        argv if argv is not None else sys.argv[1:])
    if play_mode not in PLAY_MODES:
        log.error("未知 -play 模式 %s（支持 A/B/C/NONE）", play_mode)
        return 2

    mode = PLAY_MODES[play_mode] + ("（关卡静音）" if silence else "")
    log.info("启动 RaspBeat：%s%s%s", mode,
             "（标题/菜单静音）" if menu_silence else "",
             "（结算静音）" if score_silence else "")

    try:
        game_log.log_hw_init("FPGA")
        fpga = SpiFpgaLink()
        game_log.log_hw_init("屏幕（I2C）")
        display = I2cDisplay()
        display.init()
        game_log.log_hw_init_ok("FPGA / 屏幕")
    except Exception as exc:  # noqa: BLE001
        log.error("硬件初始化失败: %s", exc)
        return 1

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

    rt.boot()
    reported_errors = 0
    last_drop_warn_ms = 0
    try:
        while not rt.shutdown:
            now_ms = int(time.monotonic() * 1000)
            frame_start = time.perf_counter()
            rt.step(now_ms)
            frame_cost_ms = (time.perf_counter() - frame_start) * 1000.0
            if frame_cost_ms > FRAME_BUDGET_MS and now_ms - last_drop_warn_ms >= DROP_WARN_COOLDOWN_MS:
                game_log.log_frame_drop(frame_cost_ms, int(FRAME_BUDGET_MS))
                last_drop_warn_ms = now_ms
            time.sleep(0.005)
            if len(rt.load_errors) > reported_errors:
                for err in rt.load_errors[reported_errors:]:
                    log.error("加载错误: %s", err)
                reported_errors = len(rt.load_errors)
    except KeyboardInterrupt:
        log.info("收到 Ctrl+C，退出")
    finally:
        rt.close()
    log.info("程序结束")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
