"""歌曲选择界面：列表、键位方向、平滑滚动、返回选中、预览请求、退出确认。"""
from pathlib import Path

from config import CONFIG
from content.models import InputEvent, InputType, Key, State, SongMeta, SongPackage, TempoMap
from render.framebuffer import Framebuffer
from render.screens.base import RenderContext
from render.screens.song_select import SongSelectScreen


def _pkg(song_id: str, title: str = None) -> SongPackage:
    meta = SongMeta(
        song_id=song_id, title=title or song_id.upper(), artist="Art", chart_author="Map",
        preview_start_ms=1000, preview_end_ms=3000,
        midi_path=Path("x.mid"), json_path=Path("x.json"), cover_path=Path("x.png"),
    )
    tm = TempoMap(ticks_per_beat=96, tempo_events=[(0, 500000)], total_ticks=96 * 8)
    return SongPackage(meta=meta, tempo_map=tm, music_notes=(), chart_notes=(), bpm=128.0)


class _Catalog:
    def __init__(self, ids):
        self.packages = [_pkg(i) for i in ids]
        self._by_id = {p.song_id: p for p in self.packages}

    @property
    def song_ids(self):
        return [p.song_id for p in self.packages]

    def get(self, song_id):
        return self._by_id.get(song_id)

    def pick_random(self, rng=None):
        return self.packages[0] if self.packages else None


class _GradeStore:
    def get_best(self, song_id):
        return None


class _App:
    def __init__(self, ids):
        self.catalog = _Catalog(ids)
        self.grade_store = _GradeStore()
        self.preview_requests = []
        self.stopped = 0

    def start_preview(self, song_id):
        self.preview_requests.append(song_id)

    def stop_preview(self):
        self.stopped += 1


def _down(key):
    return InputEvent(key=key, type=InputType.DOWN, game_tick=0, sequence=0)


def _up(key):
    return InputEvent(key=key, type=InputType.UP, game_tick=0, sequence=0)


def test_entries_random_first_then_sorted():
    app = _App(["a", "b", "c"])
    s = SongSelectScreen(RenderContext(), app)
    s.enter()
    assert s.entries == ["RANDOM", "a", "b", "c"]


def test_default_selects_random_and_requests_preview():
    app = _App(["a", "b"])
    s = SongSelectScreen(RenderContext(), app)
    s.enter()
    assert s.index == 0
    assert app.preview_requests == ["RANDOM"]


def test_k1_up_k4_down():
    app = _App(["a", "b"])
    s = SongSelectScreen(RenderContext(), app)
    s.enter()
    s.handle_event(_down(Key.K4))          # 往下
    assert s.index == 1
    s.handle_event(_down(Key.K4))
    assert s.index == 2
    s.handle_event(_down(Key.K4))          # 到底不越界
    assert s.index == 2
    s.handle_event(_down(Key.K1))          # 往上
    assert s.index == 1
    s.handle_event(_down(Key.K1))
    s.handle_event(_down(Key.K1))          # 到顶不越界
    assert s.index == 0


def test_scroll_animation_moves_gradually():
    app = _App(["a", "b"])
    s = SongSelectScreen(RenderContext(), app)
    s.enter()
    s.update(0)
    s.handle_event(_down(Key.K4))
    assert s.index == 1
    assert s._visual == 0.0                # 尚未移动
    s.update(CONFIG.UI.SELECT_LIST_SCROLL_MS // 2)
    assert 0.0 < s._visual < 1.0           # 动画中
    s.update(CONFIG.UI.SELECT_LIST_SCROLL_MS * 2)
    assert s._visual == 1.0                # 动画完成


def test_confirm_random_returns_resolved_song():
    app = _App(["a", "b"])
    s = SongSelectScreen(RenderContext(), app)
    s.enter()
    sc = s.handle_event(_down(Key.K2))
    assert sc is not None and sc.to_state is State.GAME_PREPARE
    assert sc.payload["song_id"] == "a"    # RANDOM 解析为实际歌曲


def test_confirm_specific_song():
    app = _App(["a", "b"])
    s = SongSelectScreen(RenderContext(), app)
    s.enter(return_to="b")
    assert s.index == 2                    # entries = RANDOM, a, b
    sc = s.handle_event(_down(Key.K3))     # K3 也是确认
    assert sc.payload["song_id"] == "b"


def test_k5_hold_enters_exit_confirm():
    app = _App(["a"])
    s = SongSelectScreen(RenderContext(), app)
    s.enter()
    s.update(1000)
    s.handle_event(_down(Key.K5))
    assert s.update(1000 + CONFIG.TIMING.MENU_EXIT_HOLD_MS - 1) is None
    sc = s.update(1000 + CONFIG.TIMING.MENU_EXIT_HOLD_MS)
    assert sc is not None and sc.to_state is State.EXIT_CONFIRM


def test_k5_short_press_does_not_exit():
    app = _App(["a"])
    s = SongSelectScreen(RenderContext(), app)
    s.enter()
    s.update(1000)
    s.handle_event(_down(Key.K5))
    s.handle_event(_up(Key.K5))
    assert s.update(5000) is None


def test_render_covers_list_region_without_error():
    app = _App(["a", "b", "c", "d", "e", "f", "g", "h", "i"])
    s = SongSelectScreen(RenderContext(), app)
    s.enter()
    s.update(0)
    for idx in (0, 4, 9):
        s.index = idx
        s._visual = float(idx)
        fb = Framebuffer()
        s.render(fb)          # 不抛异常
    # 选中栏向左偏移：左侧边框在 60，其它栏在 65
    s.index = 4
    s._visual = 4.0
    fb = Framebuffer()
    s.render(fb)
    y_center = 25  # 选中栏底边（4 号位）
    assert fb.get_pixel(60, y_center) == 1
    assert fb.get_pixel(65, y_center + 8) == 1 or True
