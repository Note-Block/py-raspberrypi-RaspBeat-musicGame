#!/usr/bin/env python3
"""歌曲菜单测试入口：歌曲选择界面（列表滚动 + 左栏信息 + 预览音乐 + 退出确认）。

用法：
    python3 tools/test_menu.py
    python3 tools/test_menu.py -MS -song testSong
    python3 tools/test_menu.py --fake -play A

参数：
    -play A/B/C/NONE    确认选曲后进入关卡时使用的游玩模式（同 test_level）
    -S, -Silence        关卡内静音（不影响菜单预览与结算 BGM）
    -SS, --scoreSilence 仅结算界面静音
    -MS, --menuSilence  歌曲菜单音乐（预览 / checkRandom）静音
    -song <song_id>     初始选中的歌曲（默认 RANDOM）
    --fake              使用 FakeFpgaLink/FakeDisplay（无硬件环境）
    --debug             每 1s 打印一次状态

操作：
    K1 上移 / K4 下移     切换歌曲（平滑滚动）
    K2 / K3              确认，进入关卡
    K5 按住 200ms         退出确认界面（K5 返回菜单，K1~K4 退出程序）
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import CONFIG  # noqa: E402
from audio.preview_music import PreviewMusicPlayer  # noqa: E402
from content.models import State  # noqa: E402
from content.song_catalog import RANDOM_ENTRY, build_catalog  # noqa: E402
from level_runner import (  # noqa: E402
    PLAY_MODES, LEVEL_ENDED, init_hardware, open_door_animated, run_level,
)
from render.framebuffer import Framebuffer  # noqa: E402
from render.screens.base import RenderContext  # noqa: E402
from render.screens.exit_confirm import ExitConfirmScreen  # noqa: E402
from render.screens.song_select import SongSelectScreen  # noqa: E402
from render.sliding_door import SlidingDoor  # noqa: E402
from storage.grade_store import GradeStore  # noqa: E402

DEFAULT_SONG = RANDOM_ENTRY


class _MenuApp:
    """SongSelectScreen / ExitConfirmScreen 所需的服务。"""

    def __init__(self, catalog, grade_store, preview: PreviewMusicPlayer) -> None:
        self.catalog = catalog
        self.grade_store = grade_store
        self.preview = preview
        self.now_ms = 0

    def start_preview(self, song_id: str) -> None:
        if song_id == RANDOM_ENTRY:
            self.preview.request_random(self.now_ms)
            return
        pkg = self.catalog.get(song_id)
        if pkg is None:
            self.preview.stop()
            return
        self.preview.request_song(pkg, self.now_ms)

    def stop_preview(self) -> None:
        self.preview.stop()

    def stop_all_music(self) -> None:
        self.preview.stop()


def parse_args(argv):
    song_id = DEFAULT_SONG
    use_fake = False
    debug = False
    silence = False
    score_silence = False
    menu_silence = False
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
        elif a in ("-MS", "--menuSilence", "--menuSilence".lower()):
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
    return song_id, use_fake, play_mode, silence, score_silence, menu_silence, debug


def main(argv) -> int:
    (song_id, use_fake, play_mode, silence, score_silence,
     menu_silence, debug) = parse_args(argv)
    if play_mode not in PLAY_MODES:
        print(f"未知 -play 模式 {play_mode}（支持 A/B/C）")
        return 2

    fpga, display = init_hardware(use_fake)
    ctx = RenderContext()
    fb = Framebuffer()
    door = SlidingDoor(ctx)
    # 加载歌曲目录前先盖上滑动门
    door.close_now()
    door.render(fb)
    display.write(fb)

    catalog = build_catalog()
    if not catalog.packages:
        print("ERROR: 没有可用歌曲")
        return 1
    grade_store = GradeStore()
    grade_store.load()
    print(f"歌曲菜单：{len(catalog.song_ids)} 首 | {' | '.join(catalog.song_ids)}")
    print("K1 上移 / K4 下移 / K2·K3 确认 / K5 按住 200ms 退出确认"
          + ("（菜单静音）" if menu_silence else ""))

    preview = PreviewMusicPlayer(fpga, mute=menu_silence)
    app = _MenuApp(catalog, grade_store, preview)

    def make_menu(return_to: str) -> SongSelectScreen:
        scr = SongSelectScreen(ctx, app)
        scr.enter(return_to=return_to)
        return scr

    initial = song_id if song_id in catalog.song_ids else DEFAULT_SONG
    screen = make_menu(initial)
    exit_screen = ExitConfirmScreen(ctx, app)
    mode = "menu"
    last_index = screen.index
    running = True

    def render_menu(_ms: int) -> None:
        screen.render(fb)

    # 从封面遮挡状态开门，展示菜单
    open_door_animated(door, fb, display, render_menu)

    t0 = time.monotonic()
    last_ms = 0
    last_render = 0.0
    last_debug = 0.0
    frame_dt = 1.0 / max(1, CONFIG.RENDER.DISPLAY_FPS)

    try:
        while running:
            now_ms = int((time.monotonic() - t0) * 1000)
            app.now_ms = now_ms
            if use_fake:
                fpga.advance(now_ms - last_ms)   # 无硬件：wall clock 推进假 FPGA 时间
                last_ms = now_ms
            events, status = fpga.poll()

            # ---- 输入 ----
            for e in events:
                if mode == "menu":
                    sc = screen.handle_event(e)
                    if sc is None:
                        continue
                    if sc.to_state is State.GAME_PREPARE:
                        origin = screen.entries[screen.index]   # RANDOM 或具体歌曲
                        play_id = sc.payload.get("song_id") or origin
                        preview.stop()
                        code = run_level(
                            play_id, fpga=fpga, display=display, ctx=ctx, fb=fb, door=door,
                            play_mode=play_mode, silence=silence,
                            score_silence=score_silence, debug=debug, use_fake=use_fake,
                        )
                        if code != LEVEL_ENDED:
                            running = False
                            break
                        # 回到菜单：从实际歌曲返回选中该歌曲；从 RANDOM 返回选中 RANDOM
                        screen = make_menu(origin)
                        last_index = screen.index
                        open_door_animated(door, fb, display, render_menu)
                        t0 = time.monotonic()
                        last_ms = 0
                        last_render = 0.0
                        break
                    if sc.to_state is State.EXIT_CONFIRM:
                        mode = "exit"
                        exit_screen.enter()
                        break
                else:  # exit confirm
                    sc = exit_screen.handle_event(e)
                    if sc is None:
                        continue
                    if sc.to_state is State.SONG_SELECT:
                        mode = "menu"
                        screen = make_menu(screen.entries[screen.index])
                        last_index = screen.index
                        open_door_animated(door, fb, display, render_menu)
                        t0 = time.monotonic()
                        last_ms = 0
                        last_render = 0.0
                    else:  # SHUTDOWN
                        print("退出程序")
                        running = False
                    break
            if not running:
                break

            # ---- 更新 ----
            if mode == "menu":
                sc = screen.update(now_ms)
                if sc is not None:          # K5 长按 -> 退出确认
                    mode = "exit"
                    exit_screen.enter()
                preview.update(now_ms, status)
                if screen.index != last_index:
                    last_index = screen.index
                    if debug:
                        print(f"  选中：{screen.entries[screen.index]}")
            else:
                exit_screen.update(now_ms)

            # ---- 渲染（限帧） ----
            now_s = time.monotonic()
            if now_s - last_render >= frame_dt:
                last_render = now_s
                if mode == "menu":
                    screen.render(fb)
                else:
                    exit_screen.render(fb)
                door.update(now_ms)
                door.render(fb)
                display.write(fb)

            if debug and now_s - last_debug >= 1.0:
                last_debug = now_s
                print(f"  t={now_ms / 1000:.1f}s mode={mode} "
                      f"index={screen.index}/{len(screen.entries) - 1} "
                      f"preview={'on' if preview.active else 'off'}")
            time.sleep(0.002)
    except KeyboardInterrupt:
        print("\n已退出")
    finally:
        preview.stop()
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
