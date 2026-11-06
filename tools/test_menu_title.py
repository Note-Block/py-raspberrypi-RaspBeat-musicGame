#!/usr/bin/env python3
"""加载 → 标题 → 歌曲菜单 → 关卡 全流程测试入口。

用法：
    python3 tools/test_menu_title.py
    python3 tools/test_menu_title.py -MS --fake
    python3 tools/test_menu_title.py -play B -song checkpoint -S -SS

参数：
    -play A             全部击中（全 PURE 自动演奏）
    -play B             模拟人：按键带随机偏移，走真实判定窗口
    -play C             无自动演奏（真实按键），但血量归零不会结束（不死）
    -Silence            关卡内静音（不影响标题/菜单/结算音乐）
    -SS, --scoreSilence 仅结算界面静音
    --MS                标题音乐 + 菜单预览音乐静音
    -song <song_id>     菜单初始选中的歌曲（默认 RANDOM）
    --fake              使用 FakeFpgaLink/FakeDisplay（无硬件环境）
    --debug             每 1s 打印状态
    --no-autoplay       无自动演奏（真实按键），血量归零正常结束（会死）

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

from config import CONFIG  # noqa: E402
from content.models import State  # noqa: E402
from core.runtime import Runtime  # noqa: E402
from hardware.display_i2c import FakeDisplay, I2cDisplay  # noqa: E402
from hardware.fpga_link import FakeFpgaLink, SpiFpgaLink  # noqa: E402
from storage.grade_store import GradeStore  # noqa: E402

PLAY_MODES = {
    "A": "全 PURE 自动演奏",
    "B": "模拟人（随机偏移）",
    "C": "无自动演奏·不死（真实按键）",
    "NONE": "无自动演奏·会死（真实按键）",
}
JITTER_MS = {"A": 0, "B": 80, "C": 0, "NONE": 0}


def parse_args(argv):
    song_id = None            # None = 默认 RANDOM
    use_fake = False
    debug = False
    silence = False
    score_silence = False
    menu_silence = False
    title_menu_mute = False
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
        elif a in ("-MS", "--menuSilence", "--menusilence"):
            menu_silence = True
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
    return (song_id, use_fake, play_mode, silence, score_silence,
            menu_silence or title_menu_mute, debug)


def main(argv) -> int:
    (song_id, use_fake, play_mode, silence, score_silence,
     title_menu_mute, debug) = parse_args(argv)
    if play_mode not in PLAY_MODES:
        print(f"未知 -play 模式 {play_mode}（支持 A/B/C）")
        return 2

    if use_fake:
        fpga, display = FakeFpgaLink(), FakeDisplay()
    else:
        fpga = SpiFpgaLink()
        display = I2cDisplay()
        display.init()

    rt = Runtime(
        fpga, display, grade_store=GradeStore(),
        autoplay=play_mode in ("A", "B"),
        autoplay_jitter_ms=JITTER_MS[play_mode],
        level_mute=silence,
        invincible=play_mode in ("A", "B", "C"),
        title_menu_mute=title_menu_mute,
        sync_load=False,
        initial_song_id=song_id,
    )
    if score_silence:
        rt.result_music.mute = True

    mode = PLAY_MODES[play_mode] + ("（关卡静音）" if silence else "")
    print(f"启动：{mode}"
          + ("（标题/菜单静音）" if title_menu_mute else "")
          + ("（结算静音）" if score_silence else ""))
    print("标题任意键 → 菜单；K1 上 / K4 下 / K2·K3 确认 / K5 按住 200ms 退出")

    rt.boot()

    last_debug = 0.0
    fake_last_ms = 0
    try:
        while not rt.shutdown:
            now_ms = int(time.monotonic() * 1000)
            if use_fake:
                # 无硬件：用 wall clock 推进假 FPGA 的 game_tick
                fpga.advance(max(0, now_ms - fake_last_ms))
                fake_last_ms = now_ms
            rt.step(now_ms)
            if rt.load_errors and debug:
                for e in rt.load_errors:
                    print(f"  [warn] {e}")
                rt.load_errors.clear()
            if debug:
                now_s = time.monotonic()
                if now_s - last_debug >= 1.0:
                    last_debug = now_s
                    extra = ""
                    if rt.sm.state is State.SONG_SELECT and rt.sm.screen is not None:
                        scr = rt.sm.screen
                        extra = f" idx={scr.index}/{len(scr.entries) - 1}" \
                                f" sel={scr.entries[scr.index]}" \
                                f" preview={rt.preview.song_id or '-'}"
                    elif rt.sm.state is State.PLAYING and rt.session is not None:
                        extra = (f" tick={rt.clock.current_game_tick}"
                                 f" pure={rt.session.pure} hp={rt.session.health.value}")
                    print(f"  t={now_s:.1f}s state={rt.sm.state}"
                          f" load={rt.load_display:.2f}{extra}")
            time.sleep(0.005)
    except KeyboardInterrupt:
        print("\n已退出")
    finally:
        rt.close()

    print("结束")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
