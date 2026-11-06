"""加载画面：进度条三次减速动画 + 异步加载到 TITLE。"""
import time

from config import CONFIG
from content.models import State
from core.runtime import Runtime
from hardware.display_i2c import FakeDisplay
from hardware.fpga_link import FakeFpgaLink
from storage.grade_store import GradeStore


def _rt(tmp_path, monkeypatch=None, **kw):
    if monkeypatch is not None:
        monkeypatch.setattr("core.runtime.save_screenshot", lambda fb, song_id: None)
    else:
        import core.runtime as rt_mod
        rt_mod.save_screenshot = lambda fb, song_id: None
    path = (tmp_path / "grade.json") if tmp_path is not None else None
    return Runtime(FakeFpgaLink(), FakeDisplay(),
                   grade_store=GradeStore(path), **kw)


def _drive(rt, predicate, timeout_s: float = 25.0):
    """按真实时间驱动主循环，直到 predicate 成立。"""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_s:
        rt.step(int(time.monotonic() * 1000))
        if predicate():
            return True
        time.sleep(0.003)
    return False


def test_bar_eases_to_target(tmp_path):
    """进度条显示值按 CUBIC_OUT 平滑跟随目标值。"""
    rt = _rt(tmp_path)
    rt._bar_start_ms = 0
    rt._set_load(1.0)
    rt._update_bar(0)
    assert rt.load_display == 0.0                    # 起点
    mid = CONFIG.TIMING.LOADING_BAR_TWEEN_MS // 2
    rt._update_bar(mid)
    assert abs(rt.load_display - (1.0 - 0.5 ** 3)) < 1e-6   # CUBIC_OUT(0.5)=0.875
    assert rt.load_display > 0.5                     # 减速曲线：前半段已走完大半
    rt._update_bar(CONFIG.TIMING.LOADING_BAR_TWEEN_MS + 1)
    assert rt.load_display == 1.0


def test_async_boot_reaches_title_through_door(tmp_path, monkeypatch):
    rt = _rt(tmp_path, monkeypatch, sync_load=False)
    rt.boot()
    assert rt.sm.state is State.LOADING
    assert rt.load_progress >= 0.05

    assert _drive(rt, lambda: rt.sm.state is State.TITLE and not rt.wiping), \
        f"stuck at {rt.sm.state} stage={rt._load_stage}"
    assert rt.catalog.song_ids
    assert rt.title_music.active
    assert rt.load_display == 1.0
    rt.close()


def test_progress_bar_animates_while_loading(tmp_path, monkeypatch):
    """加载过程中显示值应逐步上升（不是 0 -> 100 突变）。"""
    rt = _rt(tmp_path, monkeypatch, sync_load=False)
    rt.boot()
    seen = set()

    def check():
        seen.add(round(rt.load_display, 1))
        return rt.sm.state is State.TITLE and not rt.wiping

    assert _drive(rt, check)
    assert len(seen) >= 4          # 至少观察到 4 个不同的中间值
    assert max(seen) > 0.9
    rt.close()


def test_loading_holds_at_100_percent(tmp_path, monkeypatch):
    """进度到 100% 后静止 LOADING_HOLD_MS 再继续。"""
    rt = _rt(tmp_path, monkeypatch, sync_load=False)
    rt.boot()
    hold = {}

    def done():
        if "t" not in hold and rt.load_progress >= 1.0 and rt._load_stage == "hold":
            hold["t"] = rt._now_ms
            hold["state"] = rt.sm.state
        return rt._load_stage == "done"

    assert _drive(rt, done)
    assert hold["state"] is State.LOADING          # 100% 时还在 loading 画面
    assert rt._now_ms - hold["t"] >= CONFIG.TIMING.LOADING_HOLD_MS - 40
    rt.close()
