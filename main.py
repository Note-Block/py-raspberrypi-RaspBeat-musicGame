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
    python3 main.py -playMusic testSong            # 播放关卡曲目（仅音乐轨道）
    python3 main.py -playMusic ToTheMilkyWay       # 播放 mid/ 下的 MIDI（全部轨道）
    python3 main.py -playMusic ToTheMilkyWay -pitch fl  # 按 FL 导出做音高补偿
    python3 main.py -playMusic testSong -pitch -12 # 指定音高偏移（半音）
    python3 main.py -playMusic testSong -loop      # 循环播放
    python3 main.py -playMusic "My Song"           # 名称含空格时用双引号括起来
    python3 main.py -playMusic "My Song" -pitch fl -loop

参数：
    -play A|B|C|NONE   游玩模式（默认 NONE；B 后可跟数字指定随机延迟 ms）
    -S                  关卡内静音（不影响标题/菜单/结算音乐）
    -SS                 仅结算界面静音
    -MS                 标题音乐 + 菜单预览音乐静音
    -simulate           桌面模拟运行（无需树莓派/FPGA，需 pygame；
                        分辨率与键位见 src/config.py 的 _Sim）
    -playMusic <名称>   独立 MIDI 播放器：只播音乐，不进游戏流程。
                        先找 song/<名称>/<名称>.mid（关卡曲目，只播音乐轨道，
                        按关卡规则补偿音高），找不到再找 mid/<名称>.mid
                        （独立 MIDI，默认播全部轨道、无音高偏移）。
                        此模式下不接受其他参数（-simulate 除外）。
    -pitch <偏移>       仅可与 -playMusic 同用：`fl` 表示该 MIDI 由 FL Studio
                        导出，按以往规则做八度补偿；也可写 ±N（半音），如 +12、-12
    -loop               仅可与 -playMusic 同用：播完从头循环，Ctrl+C 退出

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


def _is_play_music_flag(arg: str) -> bool:
    return arg in ("-playMusic", "--playmusic", "--playMusic")


def parse_play_music_args(argv):
    """解析 `-playMusic <名称> [-pitch <偏移>] [-loop]`。

    -playMusic 只接受 -pitch 与 -loop 两个附加参数，其他一律报错；
    -pitch 后面必须紧跟偏移值（fl 或带符号整数）。
    """
    from audio.midi_player import PlayMusicError, normalize_pitch_spec, strip_quotes

    name = None
    pitch_spec = None
    loop = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if _is_play_music_flag(a):
            # 带引号的名称（如 "-Song" 或 "My Song"）以引号开头，不算“缺参数”
            quoted = i + 1 < len(argv) and argv[i + 1][:1] in ('"', "'", "\u201c", "\u2018", "\uff02")
            if i + 1 >= len(argv) or (argv[i + 1].startswith("-") and not quoted):
                raise PlayMusicError("-playMusic 后面必须给出文件名称")
            name = strip_quotes(argv[i + 1])
            if not name:
                raise PlayMusicError("-playMusic 后面必须给出文件名称")
            i += 2
            continue
        if a in ("-pitch", "--pitch"):
            if i + 1 >= len(argv):
                raise PlayMusicError("-pitch 后面必须给出音高偏移（例如 +12、-12 或 fl）")
            pitch_spec = normalize_pitch_spec(argv[i + 1])
            i += 2
            continue
        if a in ("-loop", "--loop"):
            loop = True
            i += 1
            continue
        if not a.startswith("-"):
            raise PlayMusicError(
                f"无法识别的参数：{a}（文件名含空格时请用双引号括起来，"
                f'例如 -playMusic "My Song"）')
        raise PlayMusicError(f"-playMusic 不能与 {a} 同时使用")
    if name is None:
        raise PlayMusicError("-playMusic 后面必须给出文件名称")
    return name, pitch_spec, loop


def run_play_music(args, simulate: bool) -> int:
    """`-playMusic` 模式：只把 MIDI 的音乐事件下发给 FPGA，不进游戏流程。"""
    from config import tick_to_ms
    from audio.midi_player import (
        OneShotMusicPlayer, PlayMusicError, build_plan, resolve_target,
    )

    try:
        name, pitch_spec, loop = parse_play_music_args(args)
        target = resolve_target(name)
        plan = build_plan(target, pitch_spec)
    except PlayMusicError as exc:
        log.error("PlayMusic: %s", exc)
        return 2

    kind = "关卡曲目 仅音乐轨道" if target.is_song else "独立 MIDI 全部轨道"
    log.info("PlayMusic: %s [%s]%s", target.path, kind, " 循环播放" if loop else "")
    log.info("PlayMusic: 音高偏移 %+d 半音 音符 %d 音频事件 %d 时长 %.1fs",
             plan.pitch_shift, plan.note_count, len(plan.events),
             tick_to_ms(plan.total_tick) / 1000.0)
    if not plan.events:
        log.error("PlayMusic: 没有可播放的音符")
        return 1

    if simulate:
        from sim.app import create_sim_audio_link
        fpga = create_sim_audio_link()
        audio = getattr(fpga, "audio", None)
        if audio is not None and getattr(audio, "enabled", False):
            rate, ch = audio.device_info
            log.info("Simulation audio: %d Hz, %d ch", rate, ch)
    else:
        try:
            game_log.log_hw_init("FPGA")
            fpga = SpiFpgaLink()
        except Exception as exc:  # noqa: BLE001
            log.error("Hardware Error: %s", exc)
            return 1
        if not fpga.ping():
            log.error("Hardware Error: FPGA PING failed")
            return 1

    player = OneShotMusicPlayer(fpga)
    player.start(plan.events, plan.total_tick)
    sleep_s = getattr(fpga, "sleep_s", 0.005)
    total_s = tick_to_ms(plan.total_tick) / 1000.0
    next_log = 5.0
    rounds = 0
    try:
        while True:
            _, status = fpga.poll()
            if player.update(status):
                if not loop:
                    break
                rounds += 1
                log.info("PlayMusic: 第 %d 遍结束，循环重播", rounds)
                player.start(plan.events, plan.total_tick)
                next_log = 5.0
                continue
            sec = tick_to_ms(status.game_tick) / 1000.0
            if sec >= next_log:
                log.info("PlayMusic: %5.1f / %.1f s", sec, total_s)
                next_log += 5.0
            if getattr(fpga, "quit_requested", False):
                break
            time.sleep(sleep_s)
    except KeyboardInterrupt:
        log.info("Ctrl+C, Exiting")
    finally:
        player.stop()
        try:
            fpga.close()
        except Exception:  # noqa: BLE001
            pass
    log.info("PlayMusic: done")
    return 0


def main(argv=None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    simulate = "-simulate" in args or "--simulate" in args
    if simulate:
        args = [a for a in args if a not in ("-simulate", "--simulate")]
    if any(_is_play_music_flag(a) for a in args):
        return run_play_music(args, simulate)
    if any(a in ("-pitch", "--pitch", "-loop", "--loop") for a in args):
        log.error("PlayMusic: -pitch / -loop 只能与 -playMusic 一起使用")
        return 2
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
