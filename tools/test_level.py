#!/usr/bin/env python3
"""关卡测试入口：通过参数运行指定关卡（加载谱面 -> key 下落 -> MIDI 播放）。

用法：
    python3 tools/test_level.py testSong                # 真机播放，全 PURE 自动演奏
    python3 tools/test_level.py testSong --fake         # 无硬件模拟（Windows 本机）
    python3 tools/test_level.py testSong --no-autoplay  # 真机，真实按键判定

参数：
    位置参数 <song_id>      关卡目录名（song/<song_id>/），默认 testSong
    --fake                  使用 FakeFpgaLink/FakeDisplay（无硬件环境）
    --no-autoplay           关闭自动演奏，按真实 K1~K5 输入判定（开发中）
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from config import CONFIG  # noqa: E402
from content.song_loader import load_song  # noqa: E402
from core.game_clock import GameClock  # noqa: E402
from gameplay.game_session import GameSession  # noqa: E402
from render.framebuffer import Framebuffer  # noqa: E402
from render.screens.base import RenderContext  # noqa: E402
from render.screens.gameplay import GameplayScreen  # noqa: E402


class _PlayApp:
    def __init__(self, session: GameSession) -> None:
        self.session = session

    def current_snapshot(self):
        return self.session.snapshot()


def parse_args(argv):
    song_id = "testSong"
    use_fake = False
    autoplay = True
    debug = False
    for a in argv:
        if a == "--fake":
            use_fake = True
        elif a == "--no-autoplay":
            autoplay = False
        elif a == "--debug":
            debug = True
        elif not a.startswith("-"):
            song_id = a
    return song_id, use_fake, autoplay, debug


def main(argv) -> int:
    song_id, use_fake, autoplay, debug = parse_args(argv)

    result = load_song(song_id)
    if not result.is_valid or result.package is None:
        print(f"歌曲 {song_id} 加载失败：")
        for e in result.errors:
            print(f"  {e}")
        return 1
    pkg = result.package

    if use_fake:
        from hardware.display_i2c import FakeDisplay
        from hardware.fpga_link import FakeFpgaLink
        fpga = FakeFpgaLink()
        display = FakeDisplay()
    else:
        from hardware.display_i2c import I2cDisplay
        from hardware.fpga_link import SpiFpgaLink
        fpga = SpiFpgaLink()
        display = I2cDisplay()
        display.init()

    clock = GameClock()
    session = GameSession(pkg, fpga, clock, autoplay=autoplay,
                          start_delay_ms=CONFIG.TIMING.START_DELAY_MS)
    session.prepare()
    session.begin_prepare(0)

    ctx = RenderContext()
    app = _PlayApp(session)
    screen = GameplayScreen(ctx, app)
    fb = Framebuffer()

    mode = "全 PURE 自动演奏" if autoplay else "真实按键判定"
    print(f"播放 {song_id}「{pkg.meta.title}」：{mode}，Ctrl+C 退出")
    print(f"  谱面音符={len(pkg.chart_notes)} 音乐事件={len(session.audio_events)} "
          f"时长={pkg.total_ms/1000:.1f}s")

    # 3s 准备（game_tick=0，仅显示轨道线与 GUI）
    prep_t0 = time.monotonic()
    while time.monotonic() - prep_t0 < CONFIG.TIMING.PREPARE_MS / 1000.0:
        now_ms = int((time.monotonic() - prep_t0) * 1000)
        screen.update(now_ms)
        screen.render(fb)
        display.write(fb)
        time.sleep(0.02)

    session.start_playing()

    t0 = time.monotonic()
    last_ms = 0
    last_debug = 0.0
    try:
        while session.state != GameSession.ENDED:
            now_ms = int((time.monotonic() - t0) * 1000)
            if use_fake:
                fpga.advance(now_ms - last_ms)   # 无硬件：wall clock 推进假 FPGA 时间
                last_ms = now_ms
            session.tick()
            screen.update(now_ms)
            screen.render(fb)
            display.write(fb)
            if debug:
                now_s = time.monotonic() - t0
                if now_s - last_debug >= 1.0:
                    last_debug = now_s
                    print(f"  t={now_s:.1f}s game_tick={clock.current_game_tick} "
                          f"pure={session.pure} health={session.health.value}")
            time.sleep(0.005)
    except KeyboardInterrupt:
        print("已退出")
    finally:
        session.stop()
        try:
            display.close()
        except Exception:  # noqa: BLE001
            pass

    print(f"播放结束：PURE={session.pure} FAR={session.far} LOST={session.lost} "
          f"Combo={session.combo.max} Health={session.health.value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
