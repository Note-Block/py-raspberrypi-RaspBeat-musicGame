#!/usr/bin/env python3
"""关卡测试入口：通过参数运行指定关卡（加载谱面 -> key 下落 -> MIDI 播放）。

用法：
    python3 tools/test_level.py -play A -song testSong
    python3 tools/test_level.py -play B -Silence -song YozakuraKaidou
    python3 tools/test_level.py -play C          # 无自动演奏，真实按键
    python3 tools/test_level.py --fake           # 无硬件模拟（Windows 本机）

参数：
    -play A             全部击中（全 PURE 自动演奏）
    -play B             模拟人：按键带随机偏移（默认 ±120ms），走真实判定窗口
    -play C             无自动演奏（真实按键），但血量归零不会结束（不死）
    -Silence            静音播放（不发送音频事件给蜂鸣器），不影响结算 BGM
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
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from config import CONFIG  # noqa: E402
from content.song_loader import load_song  # noqa: E402
from core.game_clock import GameClock  # noqa: E402
from gameplay.game_session import GameSession, replay_skip_ms  # noqa: E402
from render.framebuffer import Framebuffer  # noqa: E402
from render.screens.base import RenderContext  # noqa: E402
from render.screens.gameplay import GameplayScreen  # noqa: E402
from render.screens.pause import PauseScreen  # noqa: E402
from render.screens.result import ResultScreen  # noqa: E402
from render.sliding_door import SlidingDoor  # noqa: E402
from audio.result_music import ResultMusicPlayer  # noqa: E402
from content.models import InputType, State  # noqa: E402

PLAY_MODES = {
    "A": "全 PURE 自动演奏",
    "B": "模拟人（±30ms 随机偏移）",
    "C": "无自动演奏·不死（真实按键）",
    "NONE": "无自动演奏·会死（真实按键）",
}
JITTER_MS = {"A": 0, "B": 80, "C": 0, "NONE": 0}


class _PlayApp:
    def __init__(self, session: GameSession) -> None:
        self.session = session

    def current_snapshot(self):
        return self.session.snapshot()

    def pause_game_music(self):
        self.session.fpga.pause_game()


class _ResultApp:
    """ResultScreen 所需 App 服务（结果 + 目录查询）。"""

    def __init__(self, result, song_id: str, catalog) -> None:
        self.current_result = result
        self._song_id = song_id
        self.catalog = catalog

    def current_song_id(self):
        return self._song_id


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


def _pause_phase(session, pause_screen, screen, fb, display, fpga, use_fake) -> str:
    """暂停菜单循环。返回 "CONTINUE" / "REPLAY" / "BACK_TO_MENU"。"""
    pause_screen.enter()
    t0 = time.monotonic()
    last_ms = 0
    while True:
        now_ms = int((time.monotonic() - t0) * 1000)
        if use_fake:
            fpga.advance(now_ms - last_ms)   # 暂停中 game_tick 不推进（FakeFpgaLink 已 paused）
            last_ms = now_ms
        events, _ = fpga.poll()
        for e in events:
            # 暂停前按住的键不路由给暂停菜单（输入重新武装）
            if not session.track_pause_input(e):
                continue
            sc = pause_screen.handle_event(e)
            if sc is not None:
                if sc.to_state is State.PLAYING:
                    return "CONTINUE"
                if sc.to_state is State.GAME_PREPARE:
                    return "REPLAY"
                return "BACK_TO_MENU"
        # 冻结的游戏画面 < 暂停图层
        screen.render(fb)
        pause_screen.render(fb)
        display.write(fb)
        time.sleep(0.01)


def main(argv) -> int:
    song_id, use_fake, play_mode, silence, score_silence, debug = parse_args(argv)
    if play_mode not in PLAY_MODES:
        print(f"未知 -play 模式 {play_mode}（支持 A/B/C）")
        return 2

    # 先初始化硬件与渲染上下文：滑动门要在加载之前盖上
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

    ctx = RenderContext()
    fb = Framebuffer()
    door = SlidingDoor(ctx)
    door.close_now()
    door.render(fb)
    display.write(fb)

    result = load_song(song_id)
    if not result.is_valid or result.package is None:
        print(f"歌曲 {song_id} 加载失败：")
        for e in result.errors:
            print(f"  {e}")
        return 1
    pkg = result.package

    clock = GameClock()
    autoplay = play_mode in ("A", "B")
    invincible = play_mode in ("A", "B", "C")  # A/B/C 血量归零不结束；NONE 会死
    session = GameSession(pkg, fpga, clock, autoplay=autoplay,
                          start_delay_ms=CONFIG.TIMING.START_DELAY_MS,
                          autoplay_jitter_ms=JITTER_MS[play_mode],
                          mute=silence, invincible=invincible)
    session.prepare()
    session.begin_prepare(0)

    app = _PlayApp(session)
    screen = GameplayScreen(ctx, app)
    pause_screen = PauseScreen(ctx, app)

    mode = PLAY_MODES[play_mode] + ("（静音）" if silence else "")
    print(f"播放 {song_id}「{pkg.meta.title}」：{mode}，Ctrl+C 退出")
    print(f"  谱面音符={len(pkg.chart_notes)} 音乐事件={len(session.audio_events)} "
          f"时长={pkg.total_ms/1000:.1f}s")

    # 3s 准备（game_tick=0，仅显示轨道线与 GUI）。
    # 开门动画开始的瞬间同时开始关卡（准备阶段）。
    prep_t0 = time.monotonic()
    door.start_open(0)
    while time.monotonic() - prep_t0 < CONFIG.TIMING.PREPARE_MS / 1000.0:
        now_ms = int((time.monotonic() - prep_t0) * 1000)
        screen.update(now_ms)
        screen.render(fb)
        door.update(now_ms)
        door.render(fb)
        display.write(fb)
        time.sleep(0.02)

    session.start_playing()

    t0 = time.monotonic()
    last_ms = 0
    last_debug = 0.0
    completed = False
    final_now_ms = 0
    try:
        while True:
            if session.state == GameSession.ENDED:
                completed = True
                break
            now_ms = int((time.monotonic() - t0) * 1000)
            if use_fake:
                fpga.advance(now_ms - last_ms)   # 无硬件：wall clock 推进假 FPGA 时间
                last_ms = now_ms
            session.tick()
            if session.pause_requested:
                # K5 长按 500ms：进入暂停菜单
                session.pause(session.pause_request_tick)
                action = _pause_phase(session, pause_screen, screen, fb, display, fpga, use_fake)
                if action == "CONTINUE":
                    session.resume()
                    t0 = time.monotonic()
                    last_ms = 0
                elif action == "REPLAY":
                    print("  重新开始本关（REPLAY）")
                    # 先关门（动画盖住暂停画面），门后清空谱面重建 Session，再开门
                    close_t0 = time.monotonic()
                    door.start_close(0)
                    while not door.is_closed:
                        cms = int((time.monotonic() - close_t0) * 1000)
                        screen.render(fb)      # 旧画面冻结（暂停中的谱面）
                        door.update(cms)
                        door.render(fb)
                        display.write(fb)
                        time.sleep(0.01)
                    session.stop()
                    # REPLAY：有前奏时跳过前奏，直接来到「前奏还剩 3s」的位置
                    session = GameSession(pkg, fpga, clock, autoplay=autoplay,
                                          start_delay_ms=CONFIG.TIMING.START_DELAY_MS,
                                          autoplay_jitter_ms=JITTER_MS[play_mode],
                                          mute=silence, invincible=invincible,
                                          skip_ms=replay_skip_ms(pkg, CONFIG.TIMING.START_DELAY_MS))
                    session.prepare()
                    session.begin_prepare(0)
                    app = _PlayApp(session)
                    screen = GameplayScreen(ctx, app)
                    pause_screen = PauseScreen(ctx, app)
                    # 重新经历 3s 准备：滑动门开门瞬间开始
                    prep_t0 = time.monotonic()
                    door.start_open(0)
                    while time.monotonic() - prep_t0 < CONFIG.TIMING.PREPARE_MS / 1000.0:
                        pms = int((time.monotonic() - prep_t0) * 1000)
                        screen.update(pms)
                        screen.render(fb)
                        door.update(pms)
                        door.render(fb)
                        display.write(fb)
                        time.sleep(0.02)
                    session.start_playing()
                    t0 = time.monotonic()
                    last_ms = 0
                    last_debug = 0.0
                else:  # BACK_TO_MENU
                    print("  返回选歌（test_level 无选歌界面，退出关卡）")
                    break
            screen.update(now_ms)
            screen.render(fb)
            door.update(now_ms)
            door.render(fb)
            display.write(fb)
            if debug:
                now_s = time.monotonic() - t0
                if now_s - last_debug >= 1.0:
                    last_debug = now_s
                    print(f"  t={now_s:.1f}s game_tick={clock.current_game_tick} "
                          f"pure={session.pure} health={session.health.value}")
            time.sleep(0.005)
        final_now_ms = int((time.monotonic() - t0) * 1000)
    except KeyboardInterrupt:
        print("已退出")
    finally:
        # 正常通关：保留音乐流（尾奏继续跨门播放）；失败时音乐已停止
        keep_stream = None
        if completed and session.music.active and not session.music.finished:
            keep_stream = session.music
        session.stop(keep_audio=keep_stream is not None)

    # ---- 结算阶段：关门 -> 加载结算 -> 开门（开门瞬间起 BGM） ----
    if completed:
        # 关卡结束：关门（200ms 动画盖住最后一帧）。尾奏在门后继续播
        close_t0 = time.monotonic()
        door.start_close(0)
        while not door.is_closed:
            now_ms = int((time.monotonic() - close_t0) * 1000)
            screen.update(final_now_ms)
            screen.render(fb)
            door.update(now_ms)
            door.render(fb)
            if keep_stream is not None:
                _, st = fpga.poll()
                keep_stream.update(st.game_tick, st)
            display.write(fb)
            time.sleep(0.01)

        from datetime import datetime
        from content.song_catalog import build_catalog
        game_result = session.finish(datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
        print(f"结算：{game_result.song_id} Grade={game_result.grade.value} "
              f"Score={game_result.score} Status={game_result.status.value}")
        print(f"  PURE={game_result.pure} FAR={game_result.far} LOST={game_result.lost} "
              f"Accuracy={game_result.accuracy:.1f}% MaxCombo={game_result.max_combo}")

        catalog = build_catalog()
        result_screen = ResultScreen(ctx, _ResultApp(game_result, song_id, catalog))
        result_screen.enter()

        music = None
        if not score_silence:
            music = ResultMusicPlayer(fpga)
        print(f"结算界面显示中：等待 {CONFIG.TIMING.RESULT_RETURN_DELAY_MS // 1000}s 后按 K5 退出（Ctrl+C 也可）")
        result_t0 = time.monotonic()
        # 开门：结算 BGM 在 max(尾奏结束, 开门瞬间) 开始循环
        door.start_open(0)
        bgm_started = False
        if music is not None and (keep_stream is None or keep_stream.finished):
            music.start_for_status(game_result.status)
            bgm_started = True
            print(f"  结算 BGM：{'fail.mid' if game_result.status.value == 'L' else 'complete.mid'} 循环播放")
        elif music is None:
            print("  结算界面静音（-SS）")
        else:
            print("  尾奏继续播放，结束后接结算 BGM")
        try:
            while True:
                now_ms = int((time.monotonic() - result_t0) * 1000)
                events, status = fpga.poll()
                if keep_stream is not None:
                    keep_stream.update(status.game_tick, status)
                    if keep_stream.finished and music is not None and not bgm_started:
                        music.start_for_status(game_result.status)
                        bgm_started = True
                if music is not None:
                    music.update(status.game_tick, status)
                if use_fake:
                    fpga.advance(10)
                result_screen.update(now_ms)
                result_screen.render(fb)
                door.update(now_ms)
                door.render(fb)
                display.write(fb)
                if now_ms >= CONFIG.TIMING.RESULT_RETURN_DELAY_MS:
                    if any(e.type is InputType.DOWN and e.key.value == 5 for e in events):
                        break
                time.sleep(0.01)
        except KeyboardInterrupt:
            pass
        if music is not None:
            music.stop()

    try:
        display.close()
    except Exception:  # noqa: BLE001
        pass

    print(f"播放结束：PURE={session.pure} FAR={session.far} LOST={session.lost} "
          f"Combo={session.combo.max} Health={session.health.value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
