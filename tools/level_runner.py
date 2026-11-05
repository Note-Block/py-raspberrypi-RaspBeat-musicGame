"""关卡流程（准备 → 游玩 → 暂停 → 结算）：test_level 与 test_menu 共用。

约定：本模块负责所有滑动门动画，返回前门一定是「关闭」状态；
调用方（菜单）负责在展示下一画面时开门。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from config import CONFIG  # noqa: E402
from audio.result_music import ResultMusicPlayer  # noqa: E402
from content.models import InputType, State  # noqa: E402
from content.song_catalog import build_catalog  # noqa: E402
from content.song_loader import load_song  # noqa: E402
from core.game_clock import GameClock  # noqa: E402
from gameplay.game_session import GameSession  # noqa: E402
from render.framebuffer import Framebuffer  # noqa: E402
from render.screens.base import RenderContext  # noqa: E402
from render.screens.gameplay import GameplayScreen  # noqa: E402
from render.screens.pause import PauseScreen  # noqa: E402
from render.screens.result import ResultScreen  # noqa: E402
from render.sliding_door import SlidingDoor  # noqa: E402

PLAY_MODES = {
    "A": "全 PURE 自动演奏",
    "B": "模拟人（随机偏移）",
    "C": "无自动演奏·不死（真实按键）",
    "NONE": "无自动演奏·会死（真实按键）",
}
JITTER_MS = {"A": 0, "B": 80, "C": 0, "NONE": 0}

# 返回码
LEVEL_ENDED = "ended"            # 正常打完（结算界面 K5 退出后）
LEVEL_BACK_TO_MENU = "back_to_menu"  # 暂停菜单选了 BACK TO MENU
LEVEL_INTERRUPTED = "interrupted"    # Ctrl+C


class PlayApp:
    def __init__(self, session: GameSession) -> None:
        self.session = session

    def current_snapshot(self):
        return self.session.snapshot()

    def pause_game_music(self):
        self.session.fpga.pause_game()


class ResultApp:
    """ResultScreen 所需 App 服务（结果 + 目录查询）。"""

    def __init__(self, result, song_id: str, catalog) -> None:
        self.current_result = result
        self._song_id = song_id
        self.catalog = catalog

    def current_song_id(self):
        return self._song_id

    def return_song_id(self):
        return self._song_id


def init_hardware(use_fake: bool):
    """返回 (fpga, display)。"""
    if use_fake:
        from hardware.display_i2c import FakeDisplay
        from hardware.fpga_link import FakeFpgaLink
        return FakeFpgaLink(), FakeDisplay()
    from hardware.display_i2c import I2cDisplay
    from hardware.fpga_link import SpiFpgaLink
    fpga = SpiFpgaLink()
    display = I2cDisplay()
    display.init()
    return fpga, display


def new_door(ctx) -> SlidingDoor:
    return SlidingDoor(ctx)


def close_door_animated(door: SlidingDoor, fb: Framebuffer, display,
                        render_under, update_under=None) -> None:
    """播放关门动画；render_under(now_ms) 绘制门下方的画面。"""
    t0 = time.monotonic()
    door.start_close(0)
    while not door.is_closed:
        now_ms = int((time.monotonic() - t0) * 1000)
        if update_under is not None:
            update_under(now_ms)
        render_under(now_ms)
        door.update(now_ms)
        door.render(fb)
        display.write(fb)
        time.sleep(0.01)


def open_door_animated(door: SlidingDoor, fb: Framebuffer, display,
                       render_under, update_under=None) -> None:
    """播放开门动画；开门瞬间起门下方即为要展示的画面。"""
    t0 = time.monotonic()
    door.start_open(0)
    while door.animating or not door.is_open:
        now_ms = int((time.monotonic() - t0) * 1000)
        if update_under is not None:
            update_under(now_ms)
        render_under(now_ms)
        door.update(now_ms)
        door.render(fb)
        display.write(fb)
        time.sleep(0.01)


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


def run_level(song_id: str, *, fpga, display, ctx: RenderContext, fb: Framebuffer,
              door: SlidingDoor, play_mode: str = "A", silence: bool = False,
              score_silence: bool = False, debug: bool = False,
              use_fake: bool = False) -> str:
    """运行一个完整关卡。返回 LEVEL_ENDED / LEVEL_BACK_TO_MENU / LEVEL_INTERRUPTED。

    返回时滑动门已关闭（由调用方决定何时开门）。
    """
    result = load_song(song_id)
    if not result.is_valid or result.package is None:
        print(f"歌曲 {song_id} 加载失败：")
        for e in result.errors:
            print(f"  {e}")
        return LEVEL_INTERRUPTED
    pkg = result.package

    clock = GameClock()
    autoplay = play_mode in ("A", "B")
    invincible = play_mode in ("A", "B", "C")  # A/B/C 血量归零不结束；NONE 会死
    jitter = JITTER_MS.get(play_mode, 0)

    def make_session() -> GameSession:
        sess = GameSession(pkg, fpga, clock, autoplay=autoplay,
                           start_delay_ms=CONFIG.TIMING.START_DELAY_MS,
                           autoplay_jitter_ms=jitter,
                           mute=silence, invincible=invincible)
        sess.prepare()
        sess.begin_prepare(0)
        return sess

    session = make_session()
    app = PlayApp(session)
    screen = GameplayScreen(ctx, app)
    pause_screen = PauseScreen(ctx, app)

    mode = PLAY_MODES.get(play_mode, play_mode) + ("（静音）" if silence else "")
    print(f"播放 {song_id}「{pkg.meta.title}」：{mode}，Ctrl+C 退出")
    print(f"  谱面音符={len(pkg.chart_notes)} 音乐事件={len(session.audio_events)} "
          f"时长={pkg.total_ms/1000:.1f}s")

    # 3s 准备（game_tick=0，仅显示轨道线与 GUI）。开门动画开始的瞬间开始关卡。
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
    action_out = LEVEL_INTERRUPTED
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
                # K5 长按：进入暂停菜单
                session.pause(session.pause_request_tick)
                pause_action = _pause_phase(session, pause_screen, screen, fb, display, fpga, use_fake)
                if pause_action == "CONTINUE":
                    session.resume()
                    t0 = time.monotonic()
                    last_ms = 0
                elif pause_action == "REPLAY":
                    print("  重新开始本关（REPLAY）")
                    # 先关门（动画盖住暂停画面），门后清空谱面重建 Session，再开门
                    close_door_animated(door, fb, display,
                                        render_under=lambda _ms: screen.render(fb),
                                        update_under=lambda ms: screen.update(ms))
                    session.stop()
                    session = make_session()
                    app = PlayApp(session)
                    screen = GameplayScreen(ctx, app)
                    pause_screen = PauseScreen(ctx, app)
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
                    print("  返回选歌（BACK TO MENU）")
                    action_out = LEVEL_BACK_TO_MENU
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
        action_out = LEVEL_INTERRUPTED
    finally:
        session.stop()

    if not completed:
        # BACK TO MENU / Ctrl+C：关门后交给调用方展示下一画面
        close_door_animated(door, fb, display,
                            render_under=lambda _ms: screen.render(fb),
                            update_under=lambda ms: screen.update(ms))
        print(f"播放结束：PURE={session.pure} FAR={session.far} LOST={session.lost} "
              f"Combo={session.combo.max} Health={session.health.value}")
        return action_out

    # ---- 结算阶段：关门 -> 加载结算 -> 开门（开门瞬间起 BGM） ----
    close_door_animated(door, fb, display,
                        render_under=lambda _ms: screen.render(fb),
                        update_under=lambda ms: screen.update(ms))

    from datetime import datetime
    game_result = session.finish(datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    # 完整通关停留 1s 再进入结束统计；失败(L)立即进入（门已关上，等待发生在门后）
    if game_result.status.value != "L":
        time.sleep(1.0)
    print(f"结算：{game_result.song_id} Grade={game_result.grade.value} "
          f"Score={game_result.score} Status={game_result.status.value}")
    print(f"  PURE={game_result.pure} FAR={game_result.far} LOST={game_result.lost} "
          f"Accuracy={game_result.accuracy:.1f}% MaxCombo={game_result.max_combo}")

    catalog = build_catalog()
    result_screen = ResultScreen(ctx, ResultApp(game_result, song_id, catalog))
    result_screen.enter()

    music = None
    if not score_silence:
        music = ResultMusicPlayer(fpga)
    print(f"结算界面显示中：等待 {CONFIG.TIMING.RESULT_RETURN_DELAY_MS // 1000}s 后按 K5 退出（Ctrl+C 也可）")
    result_t0 = time.monotonic()
    door.start_open(0)   # 开门动画开始的瞬间播放结算 BGM
    if music is not None:
        music.start_for_status(game_result.status)
        print(f"  结算 BGM：{'fail.mid' if game_result.status.value == 'L' else 'complete.mid'} 循环播放")
    else:
        print("  结算界面静音（-SS）")
    try:
        while True:
            now_ms = int((time.monotonic() - result_t0) * 1000)
            events, status = fpga.poll()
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

    # 退出结算：关门，把下一画面交给调用方
    close_door_animated(door, fb, display,
                        render_under=lambda _ms: result_screen.render(fb),
                        update_under=lambda ms: result_screen.update(ms))

    print(f"播放结束：PURE={session.pure} FAR={session.far} LOST={session.lost} "
          f"Combo={session.combo.max} Health={session.health.value}")
    return LEVEL_ENDED
