#!/usr/bin/env python3
"""RaspBeat 正式入口（树莓派 + FPGA + I2C 屏）：加载 → 标题 → 歌曲菜单 → 关卡。

用法：
    python3 main.py               # 真实按键，血量归零会死（默认 NONE）
    python3 main.py -play A       # 全 PURE 自动演奏
    python3 main.py -play B       # 模拟人（±120ms 随机偏移）
    python3 main.py -play B 80    # 模拟人（随机偏移 = 跟在其后的数字，默认 120）
    python3 main.py -play C       # 真实按键，不死
    python3 main.py -play NONE    # 真实按键，会死（默认）
    python3 main.py -simulate     # 桌面模拟（pygame 窗口 + 方波合成 + 键盘）

参数：
    -play A|B|C|NONE   游玩模式（默认 NONE；B 后可跟数字指定随机延迟 ms）
    -S                  关卡内静音（不影响标题/菜单/结算音乐）
    -SS                 仅结算界面静音
    -MS                 标题音乐 + 菜单预览音乐静音
    -simulate           桌面模拟运行（无需树莓派/FPGA，需 pygame；
                        分辨率与键位见 src/config.py 的 _Sim）

操作：
    标题：任意键进入菜单
    菜单：K1 上 / K4 下，K2·K3 确认进入关卡，K5 按住 200ms 退出确认
    退出确认：K5 返回菜单，K1~K4 退出程序
    关卡内：K5 按住暂停

    模拟模式下按键映射默认 K1~K5 = D / F / J / K / Esc（可在 _Sim 中改）。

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
from config import CONFIG as CONFIG_LIVE  # noqa: E402
from hardware.display_i2c import I2cDisplay  # noqa: E402
from hardware.fpga_link import SpiFpgaLink  # noqa: E402
from storage.grade_store import GradeStore  # noqa: E402

PLAY_MODES = {
    "A": "AutoPlay",
    "B": "Simulated Player",
    "C": "No Dead",
    "NONE": "Normal",
}
JITTER_MS = {"A": 0, "B": 120, "C": 0, "NONE": 0}


def parse_args(argv):
    silence = False
    score_silence = False
    menu_silence = False
    play_mode = "NONE"
    jitter_ms = None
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
            # B 后可跟一个数字作为随机延迟（ms），例如 -play B 80
            if play_mode == "B" and i + 1 < len(argv) and argv[i + 1].isdigit():
                jitter_ms = int(argv[i + 1])
                i += 1
        i += 1
    if jitter_ms is None:
        jitter_ms = JITTER_MS.get(play_mode, 0)
    return play_mode, jitter_ms, silence, score_silence, menu_silence


def main(argv=None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    simulate = "-simulate" in args or "--simulate" in args
    if simulate:
        args = [a for a in args if a not in ("-simulate", "--simulate")]
    play_mode, jitter_ms, silence, score_silence, menu_silence = parse_args(args)
    if play_mode not in PLAY_MODES:
        log.error("Unknown -play mode %s. A/B/C/NONE", play_mode)
        return 2

    if play_mode == "B":
        PLAY_MODES[play_mode] = f"Simulated Player [+-{jitter_ms}ms]"
    
    mode = PLAY_MODES[play_mode] + (" -Level silence" if silence else "")
    log.info("Start RaspBeat: %s%s%s", mode,
             " -Title and Menu silence" if menu_silence else "",
             " -Score silence" if score_silence else "")

    if simulate:
        # 桌面模拟：pygame 窗口 + 方波合成 + 键盘输入（不影响真机路径）
        log.info("Simulation mode: display %dx%d, keys K1/K2/K3/K4/K5 = %s/%s/%s/%s/%s",
                 128 * CONFIG_LIVE.SIM.SCALE, 64 * CONFIG_LIVE.SIM.SCALE,
                 CONFIG_LIVE.SIM.KEY_K1, CONFIG_LIVE.SIM.KEY_K2,
                 CONFIG_LIVE.SIM.KEY_K3, CONFIG_LIVE.SIM.KEY_K4,
                 CONFIG_LIVE.SIM.KEY_K5)
        from sim.app import create_sim_backend
        fpga, display = create_sim_backend()
        audio = getattr(fpga, "audio", None)
        if audio is not None and getattr(audio, "enabled", False):
            rate, ch = audio.device_info
            # 设备常把「22050 单声道」改成别的格式，打印实际值便于排查音高问题
            log.info("Simulation audio: %d Hz, %d ch", rate, ch)
        else:
            log.info("Simulation audio: disabled")
    else:
        try:
            game_log.log_hw_init("FPGA")
            fpga = SpiFpgaLink()
            game_log.log_hw_init("Display (I2C)")
            display = I2cDisplay()
            display.init()
            game_log.log_hw_init_ok("FPGA / Display")
        except Exception as exc:  # noqa: BLE001
            log.error("Hardware Error: %s", exc)
            return 1

    rt = Runtime(
        fpga, display, grade_store=GradeStore(),
        autoplay=play_mode in ("A", "B"),
        autoplay_jitter_ms=jitter_ms,
        level_mute=silence,
        invincible=play_mode in ("A", "B", "C"),
        title_menu_mute=menu_silence,
        sync_load=False,
    )
    if score_silence:
        rt.result_music.mute = True

    rt.boot()
    reported_errors = 0
    sleep_s = getattr(fpga, "sleep_s", 0.005)
    try:
        while not rt.shutdown and not getattr(fpga, "quit_requested", False):
            rt.step(int(time.monotonic() * 1000))
            time.sleep(sleep_s)
            if len(rt.load_errors) > reported_errors:
                for err in rt.load_errors[reported_errors:]:
                    log.error("Loading Error: %s", err)
                reported_errors = len(rt.load_errors)
    except KeyboardInterrupt:
        log.info("Ctrl+C, Exiting")
    finally:
        rt.close()
    log.info("Program finished")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
