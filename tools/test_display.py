#!/usr/bin/env python3
"""GUI 显示测试工具：在真实 I2C 屏幕上显示指定界面。

用法：
    python3 tools/test_display.py -title
    python3 tools/test_display.py -load 25
    python3 tools/test_display.py -game -s testSong -h 25 -t 50
    python3 tools/test_display.py -pause
    python3 tools/test_display.py -menu
    python3 tools/test_display.py -score -s testSong -h 70 60 80 100

说明：
    -title  标题界面（pressAnyKey 以 200ms 周期闪烁，Ctrl+C 退出）
    -load   加载界面，进度条停在指定百分比
    -game   游戏界面（静止）：-h 血量 0~100，-t 时间百分比 0~100
            默认判定显示 K1=PURE、K2=FAR、K3=LOST、K4 不显示
    -pause  暂停界面（选择箭头停在第一个选项，不做切换/确认）
    -menu   歌曲选择界面（默认选中第一个真实歌曲，非 RANDOM）
    -score  结算界面：-h 给出血量曲线控制点（等间隔、线性填充），
            血条按最右值；其余数值为合理固定值
"""
from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from config import CONFIG, ms_to_tick  # noqa: E402
from content.models import Grade, JudgmentType, Status  # noqa: E402
from content.song_catalog import SongCatalog, build_catalog  # noqa: E402
from render.framebuffer import Framebuffer  # noqa: E402
from render.render_snapshot import GameplaySnapshot, JudgmentDisplay  # noqa: E402
from render.screens.base import RenderContext  # noqa: E402
from render.screens.gameplay import GameplayScreen  # noqa: E402
from render.screens.loading import LoadingScreen  # noqa: E402
from render.screens.pause import PauseScreen  # noqa: E402
from render.screens.result import ResultScreen  # noqa: E402
from render.screens.song_select import SongSelectScreen  # noqa: E402
from render.screens.title import TitleScreen  # noqa: E402
from storage.grade_store import GradeStore  # noqa: E402


class _MockApp:
    """提供各 Screen 依赖的 App 服务（音频等副作用全部 no-op）。"""

    def __init__(self, catalog: Optional[SongCatalog] = None, grade_store: Optional[GradeStore] = None):
        self.catalog = catalog
        self.grade_store = grade_store
        self.load_progress = 0.0
        self.snapshot: Optional[GameplaySnapshot] = None
        self.current_result = None
        self._song_id: Optional[str] = None

    # ---- 音频副作用 no-op ----
    def start_title_music(self) -> None: ...
    def stop_title_music(self) -> None: ...
    def stop_all_music(self) -> None: ...
    def start_preview(self, song_id: str) -> None: ...
    def stop_preview(self) -> None: ...
    def pause_game_music(self) -> None: ...

    def current_snapshot(self):
        return self.snapshot

    def current_song_id(self) -> Optional[str]:
        return self._song_id

    def return_song_id(self):
        return None


def make_display():
    """初始化真实 I2C 屏幕；无 smbus2/无总线时回退 FakeDisplay（仅用于无屏环境验证）。"""
    try:
        from hardware.display_i2c import I2cDisplay
        display = I2cDisplay()
        display.init()
        return display
    except (ImportError, RuntimeError, OSError):
        from hardware.display_i2c import FakeDisplay
        print("[提示] 无法初始化真实屏幕（smbus2 或 I2C 总线不可用），使用 FakeDisplay", file=sys.stderr)
        return FakeDisplay()


def load_catalog() -> Tuple[SongCatalog, GradeStore]:
    catalog = build_catalog()
    grade_store = GradeStore()
    grade_store.load()
    return catalog, grade_store


# ---- 各界面 ----


def run_title(ctx: RenderContext, display, fb: Framebuffer) -> None:
    app = _MockApp()
    screen = TitleScreen(ctx, app)
    screen.enter()
    t0 = time.monotonic()
    print("标题界面闪烁中（亮 300ms / 灭 200ms），Ctrl+C 退出")
    try:
        while True:
            now_ms = int((time.monotonic() - t0) * 1000)
            screen.update(now_ms)
            screen.render(fb)
            display.write(fb)
            time.sleep(0.001)
    except KeyboardInterrupt:
        print("已退出")


def run_load(ctx: RenderContext, display, fb: Framebuffer, pct: int) -> None:
    app = _MockApp()
    app.load_progress = max(0.0, min(1.0, pct / 100.0))
    LoadingScreen(ctx, app).render(fb)
    display.write(fb)
    print(f"加载界面：进度 {pct}%")


def run_pause(ctx: RenderContext, display, fb: Framebuffer) -> None:
    screen = PauseScreen(ctx, _MockApp())
    screen.enter()  # index 归 0（CONTINUE）
    screen.render(fb)
    display.write(fb)
    print("暂停界面：箭头在第一个选项")


def run_menu(ctx: RenderContext, display, fb: Framebuffer) -> None:
    import random

    catalog, grade_store = load_catalog()
    # 历史成绩随机，展示列表项完整信息
    for sid in catalog.song_ids:
        grade_store.data[sid] = {
            "best_score": random.randint(0, 1000),
            "best_status": random.choice(["P", "F", "C", "L"]),
            "best_grade": random.choice(["S", "A", "B", "C", "D"]),
        }
    app = _MockApp(catalog, grade_store)
    screen = SongSelectScreen(ctx, app)
    screen.enter()  # enter 会把 index 重置为 0（RANDOM）
    screen.index = min(1, len(screen.entries) - 1)  # 第一个真实歌曲 testSong，跳过 RANDOM
    print(f"歌曲选择界面：选中 {screen.entries[screen.index]}，文字滚动展示中，Ctrl+C 退出")
    t0 = time.monotonic()
    try:
        while True:
            now_ms = int((time.monotonic() - t0) * 1000)
            screen.update(now_ms)
            screen.render(fb)
            display.write(fb)
            time.sleep(0.03)
    except KeyboardInterrupt:
        print("已退出")


def run_game(ctx: RenderContext, display, fb: Framebuffer, song_id: str, health: int, time_pct: int) -> None:
    catalog, grade_store = load_catalog()
    pkg = catalog.get(song_id)
    if pkg is None:
        print(f"歌曲 {song_id} 不存在", file=sys.stderr)
        return
    total_tick = ms_to_tick(pkg.total_ms)
    now_tick = int(total_tick * max(0, min(100, time_pct)) / 100.0)
    health = max(0, min(100, health))

    judgments = (
        JudgmentDisplay(lane=1, result=JudgmentType.PURE, expire_time=now_tick + 10000),
        JudgmentDisplay(lane=2, result=JudgmentType.FAR, expire_time=now_tick + 10000),
        JudgmentDisplay(lane=3, result=JudgmentType.LOST, expire_time=now_tick + 10000),
    )
    snap = GameplaySnapshot(
        score=800,
        grade=Grade.A,
        health=health,
        combo=50,
        accuracy=80,
        song_time_tick=now_tick,
        song_total_tick=total_tick,
        song_title=pkg.meta.title,
        notes=(),
        judgments=judgments,
    )
    app = _MockApp(catalog, grade_store)
    app.snapshot = snap
    screen = GameplayScreen(ctx, app)
    print(f"游戏界面：{song_id} 血量 {health}% 时间 {time_pct}%，歌曲名滚动中，Ctrl+C 退出")
    t0 = time.monotonic()
    try:
        while True:
            now_ms = int((time.monotonic() - t0) * 1000)
            screen.update(now_ms)
            screen.render(fb)
            display.write(fb)
            time.sleep(0.03)
    except KeyboardInterrupt:
        print("已退出")


def run_score(ctx: RenderContext, display, fb: Framebuffer, song_id: str, hp_curve: List[int]) -> None:
    catalog, grade_store = load_catalog()
    pkg = catalog.get(song_id)
    if pkg is None:
        print(f"歌曲 {song_id} 不存在", file=sys.stderr)
        return

    n = len(hp_curve)
    total_sec = max(1, int(round(pkg.total_ms / 1000)))
    # 等间隔控制点，x 均匀铺满整个关卡时间
    history = tuple((total_sec * i // (n - 1), hp_curve[i]) for i in range(n))

    from content.models import GameResult
    result = GameResult(
        song_id=song_id,
        score=800,
        grade=Grade.A,
        status=Status.C,
        pure=150,
        far=20,
        lost=15,
        accuracy=90.0,
        max_combo=100,
        health_history=history,
        completed_at="2026-01-01T00:00:00",
    )
    app = _MockApp(catalog, grade_store)
    app.current_result = result
    app._song_id = song_id
    screen = ResultScreen(ctx, app)
    screen.enter()
    print(f"结算界面：{song_id} 曲线={hp_curve} 血条={hp_curve[-1]}，标题滚动中，Ctrl+C 退出")
    t0 = time.monotonic()
    try:
        while True:
            now_ms = int((time.monotonic() - t0) * 1000)
            screen.update(now_ms)
            screen.render(fb)
            display.write(fb)
            time.sleep(0.03)
    except KeyboardInterrupt:
        print("已退出")


# ---- 参数解析（手动，避免 argparse 对单横线长选项的歧义） ----


def parse_args(argv: List[str]):
    class Args:
        mode: Optional[str] = None
        song: str = "testSong"
        health: List[int] = []
        time_pct: Optional[int] = None
        load_pct: Optional[int] = None

    opts = Args()
    modes = {
        "-title": "title",
        "-load": "load",
        "-game": "game",
        "-pause": "pause",
        "-menu": "menu",
        "-score": "score",
    }
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in modes:
            opts.mode = modes[a]
        elif a in ("-s", "--song"):
            i += 1
            opts.song = argv[i] if i < len(argv) else "testSong"
        elif a in ("-h", "--health"):
            i += 1
            while i < len(argv) and argv[i].lstrip("-").isdigit():
                opts.health.append(int(argv[i]))
                i += 1
            continue  # 已推进 i，跳过末尾 i += 1
        elif a in ("-t", "--time"):
            i += 1
            opts.time_pct = int(argv[i]) if i < len(argv) else 50
        elif opts.mode == "load" and a.lstrip("-").isdigit():
            opts.load_pct = int(a)
        i += 1
    return opts


def main(argv: List[str]) -> int:
    opts = parse_args(argv)
    if opts.mode is None:
        print(__doc__)
        return 2

    display = make_display()
    ctx = RenderContext()
    fb = Framebuffer()

    try:
        if opts.mode == "title":
            run_title(ctx, display, fb)
        elif opts.mode == "load":
            run_load(ctx, display, fb, opts.load_pct if opts.load_pct is not None else 0)
        elif opts.mode == "game":
            health = opts.health[0] if opts.health else 100
            time_pct = opts.time_pct if opts.time_pct is not None else 50
            run_game(ctx, display, fb, opts.song, health, time_pct)
        elif opts.mode == "pause":
            run_pause(ctx, display, fb)
        elif opts.mode == "menu":
            run_menu(ctx, display, fb)
        elif opts.mode == "score":
            hp = opts.health if opts.health else [100, 100, 100, 100]
            run_score(ctx, display, fb, opts.song, hp)
    finally:
        try:
            display.close()
        except Exception:  # noqa: BLE001
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
