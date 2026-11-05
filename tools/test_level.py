#!/usr/bin/env python3
"""关卡测试入口：通过参数运行指定关卡（加载谱面 -> key 下落 -> MIDI 播放）。

用法：
    python3 tools/test_level.py -play A -song testSong
    python3 tools/test_level.py -play B -Silence -song YozakuraKaidou
    python3 tools/test_level.py -play C          # 无自动演奏，真实按键
    python3 tools/test_level.py --fake           # 无硬件模拟（Windows 本机）

参数：
    -play A             全部击中（全 PURE 自动演奏）
    -play B             模拟人：按键带随机偏移，走真实判定窗口
    -play C             无自动演奏（真实按键），但血量归零不会结束（不死）
    -S, -Silence        静音播放（不发送音频事件给蜂鸣器），不影响结算 BGM
    -SS, --scoreSilence 仅结算界面静音（不播放结算 BGM）
    -song <song_id>     选择关卡（song/<song_id>/），默认 testSong
    --fake              使用 FakeFpgaLink/FakeDisplay（无硬件环境）
    --debug             每 1s 打印 game_tick/进度
    --no-autoplay       无自动演奏（真实按键），血量归零正常结束（会死）

游戏内：
    按住 K5 200ms       进入暂停菜单
    暂停菜单            K1/K4 上下选择，K2/K3 确认
                        CONTINUE 继续 / REPLAY 重开本关 / BACK TO MENU 返回
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from level_runner import PLAY_MODES, init_hardware, run_level  # noqa: E402
from render.framebuffer import Framebuffer  # noqa: E402
from render.screens.base import RenderContext  # noqa: E402
from render.sliding_door import SlidingDoor  # noqa: E402


def parse_args(argv):
    song_id = "testSong"
    use_fake = False
    debug = False
    silence = False
    score_silence = False
    play_mode = "A"
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--fake":
            use_fake = True
        elif a == "--debug":
            debug = True
        elif a in ("-S", "-Silence", "--silence"):
            silence = True
        elif a in ("-SS", "--scoreSilence"):
            score_silence = True
        elif a == "-play" and i + 1 < len(argv):
            play_mode = argv[i + 1].upper()
            i += 1
        elif a in ("-song", "--song") and i + 1 < len(argv):
            song_id = argv[i + 1]
            i += 1
        elif a == "--no-autoplay":
            play_mode = "NONE"
        elif not a.startswith("-"):
            song_id = a
        i += 1
    return song_id, use_fake, play_mode, silence, score_silence, debug


def main(argv) -> int:
    song_id, use_fake, play_mode, silence, score_silence, debug = parse_args(argv)
    if play_mode not in PLAY_MODES:
        print(f"未知 -play 模式 {play_mode}（支持 A/B/C）")
        return 2

    fpga, display = init_hardware(use_fake)
    ctx = RenderContext()
    fb = Framebuffer()
    door = SlidingDoor(ctx)
    # 加载前先盖上滑动门
    door.close_now()
    door.render(fb)
    display.write(fb)

    try:
        run_level(song_id, fpga=fpga, display=display, ctx=ctx, fb=fb, door=door,
                  play_mode=play_mode, silence=silence, score_silence=score_silence,
                  debug=debug, use_fake=use_fake)
    finally:
        try:
            display.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            fpga.close()
        except Exception:  # noqa: BLE001
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
