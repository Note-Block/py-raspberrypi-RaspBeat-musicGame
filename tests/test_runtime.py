"""Runtime 集成测试：加载 → 标题 → 菜单 → 关卡 → 结算（FakeFpgaLink + FakeDisplay）。"""
from config import CONFIG
from content.models import InputType, Key, State
from core.runtime import Runtime
from gameplay.game_session import GameSession
from hardware.display_i2c import FakeDisplay
from hardware.fpga_link import FakeFpgaLink
from storage.grade_store import GradeStore

DOOR_MS = CONFIG.DOOR.DURATION_MS


def _rt(tmp_path, monkeypatch, **kw):
    monkeypatch.setattr("core.runtime.save_screenshot", lambda fb, song_id: None)
    fpga = FakeFpgaLink()
    rt = Runtime(fpga, FakeDisplay(), grade_store=GradeStore(tmp_path / "grade.json"), **kw)
    return rt, fpga


def settle(rt, t0: int, step: int = 16, limit_ms: int = 6000) -> int:
    """推进时间直到滑动门过场结束，返回当前时间。"""
    t = t0
    rt.step(t)
    end = t0 + limit_ms
    while rt.wiping and t < end:
        t += step
        rt.step(t)
    return t


def goto_song_select(rt, fpga, t):
    fpga.inject_input(Key.K1, InputType.DOWN)   # 标题任意键
    rt.step(t)
    t = settle(rt, t)
    assert rt.sm.state is State.SONG_SELECT
    return t


def goto_song(rt, fpga, t, song_id="testSong"):
    """在菜单里选中 song_id 并确认，返回 (t, 过场结束后的时间)。"""
    screen = rt.sm.screen
    target = screen.entries.index(song_id)
    step_ms = CONFIG.UI.SELECT_LIST_SCROLL_MS + 20
    while screen.index < target:
        t += step_ms
        rt.step(t)                       # 完成上一段滚动动画
        fpga.inject_input(Key.K4, InputType.DOWN)
        fpga.inject_input(Key.K4, InputType.UP)
        rt.step(t)                       # 空闲 -> 移动一行，动画起步
    while screen.index > target:
        t += step_ms
        rt.step(t)
        fpga.inject_input(Key.K1, InputType.DOWN)
        fpga.inject_input(Key.K1, InputType.UP)
        rt.step(t)
    fpga.inject_input(Key.K2, InputType.DOWN)
    return settle(rt, t)


def play_until_level_ends(rt, fpga, t, chunk_ms=500, max_steps=600):
    """无输入快进：每帧推进一点时间，直到关卡结束（关门过场开始）。"""
    for _ in range(max_steps):
        fpga.advance(chunk_ms)
        t += 16
        rt.step(t)
        if rt.wiping or rt.sm.state is not State.PLAYING:
            return t
    raise AssertionError("level did not end")


def test_boot_ends_in_title(tmp_path, monkeypatch):
    rt, fpga = _rt(tmp_path, monkeypatch)
    rt.boot()
    assert rt.sm.state is State.TITLE
    assert rt.catalog.song_ids
    assert rt.preview.plans                    # 预览计划已预加载
    assert "RANDOM" in rt.preview.plans
    assert rt.title_music.active               # 标题音乐已开始
    rt.close()


def test_title_to_menu_via_door(tmp_path, monkeypatch):
    rt, fpga = _rt(tmp_path, monkeypatch)
    rt.boot()
    fpga.inject_input(Key.K1, InputType.DOWN)
    rt.step(0)
    assert rt.wiping                            # 按任意键后进入关门过场
    t = settle(rt, 0)
    assert rt.sm.state is State.SONG_SELECT
    assert not rt.title_music.active            # 标题音乐已停
    assert rt.sm.screen.index == 0              # 默认选中 RANDOM
    rt.close()


def test_menu_preview_starts_at_opening(tmp_path, monkeypatch):
    """菜单预览在开门瞬间请求；门开完时早已超过 200ms 防抖，应已在播放。"""
    rt, fpga = _rt(tmp_path, monkeypatch)
    rt.boot()
    t = goto_song_select(rt, fpga, 0)
    rt.step(t)
    assert rt.preview.active and rt.preview.song_id == "RANDOM"

    # 切到下一首：切歌请求后不立刻换（旧歌继续播）
    screen = rt.sm.screen
    fpga.inject_input(Key.K4, InputType.DOWN)
    rt.step(t)
    assert rt.preview.song_id == "RANDOM"       # 旧歌继续播，未被中断
    assert rt.preview._pending_id == screen.entries[screen.index]
    # 稳定 200ms 后切到新歌
    t += CONFIG.TIMING.PREVIEW_SWITCH_DEBOUNCE_MS + 20
    rt.step(t)
    assert rt.preview.song_id == screen.entries[screen.index]
    rt.close()


def test_same_song_reselect_does_not_restart(tmp_path, monkeypatch):
    """选中的就是当前正在播的歌时不重头播放。"""
    rt, fpga = _rt(tmp_path, monkeypatch)
    rt.boot()
    t = goto_song_select(rt, fpga, 0)
    t += CONFIG.TIMING.PREVIEW_SWITCH_DEBOUNCE_MS + 20
    rt.step(t)
    assert rt.preview.active and rt.preview.song_id == "RANDOM"
    phase_before = rt.preview._phase
    rt.start_preview("RANDOM")                  # 再次选中同一项
    t += CONFIG.TIMING.PREVIEW_SWITCH_DEBOUNCE_MS + 50
    rt.step(t)
    assert rt.preview.song_id == "RANDOM"
    assert rt.preview._phase >= phase_before    # 没有重新开始（阶段未回退到 0）
    rt.close()


def test_full_state_flow_to_result(tmp_path, monkeypatch):
    rt, fpga = _rt(tmp_path, monkeypatch)
    rt.boot()
    t = goto_song_select(rt, fpga, 0)
    t = goto_song(rt, fpga, t, "testSong")
    assert rt.sm.state is State.GAME_PREPARE
    assert rt.session is not None

    # 开门瞬间开始 3s 准备 -> PLAYING
    rt.step(t)
    rt.step(t + CONFIG.TIMING.PREPARE_MS + 100)
    assert rt.sm.state is State.PLAYING
    t += CONFIG.TIMING.PREPARE_MS + 200

    # 快进整首歌（无输入全部 LOST）-> 血量归零失败 -> 关门 -> RESULT
    t = play_until_level_ends(rt, fpga, t)
    assert rt.wiping
    t = settle(rt, t)
    assert rt.sm.state is State.RESULT
    assert rt.current_result is not None
    assert rt.current_result.song_id == "testSong"
    assert rt.current_result.status.value == "L"
    assert rt.result_music.active               # 结算 BGM（开门瞬间开始）
    rt.close()


def test_result_back_to_menu_keeps_selection(tmp_path, monkeypatch):
    rt, fpga = _rt(tmp_path, monkeypatch)
    rt.boot()
    t = goto_song_select(rt, fpga, 0)
    t = goto_song(rt, fpga, t, "testSong")
    rt.step(t)
    rt.step(t + CONFIG.TIMING.PREPARE_MS + 100)
    t += CONFIG.TIMING.PREPARE_MS + 200
    t = play_until_level_ends(rt, fpga, t)
    t = settle(rt, t)
    assert rt.sm.state is State.RESULT

    # 结算界面等 3s 后按 K5 返回菜单
    rt.step(t + CONFIG.TIMING.RESULT_RETURN_DELAY_MS + 50)
    fpga.inject_input(Key.K5, InputType.DOWN)
    rt.step(t + CONFIG.TIMING.RESULT_RETURN_DELAY_MS + 100)
    t = settle(rt, t + CONFIG.TIMING.RESULT_RETURN_DELAY_MS + 100)
    assert rt.sm.state is State.SONG_SELECT
    assert rt.sm.screen.entries[rt.sm.screen.index] == "testSong"
    rt.close()


def test_song_select_navigation_bounds(tmp_path, monkeypatch):
    rt, fpga = _rt(tmp_path, monkeypatch)
    rt.boot()
    t = goto_song_select(rt, fpga, 0)
    screen = rt.sm.screen
    last = len(screen.entries) - 1
    step_ms = CONFIG.UI.SELECT_LIST_SCROLL_MS + 20

    # 按住 K4：动画结束瞬间继续滚动，直到边界（不循环）
    fpga.inject_input(Key.K4, InputType.DOWN)
    rt.step(t)
    for _ in range(2 * last + 4):
        if screen.index >= last:
            break
        t += step_ms
        rt.step(t)
    fpga.inject_input(Key.K4, InputType.UP)
    t += step_ms
    rt.step(t)                              # 完成残余动画，视觉位置对齐
    assert screen.index == last

    # 按住 K1：连续回到顶部并停住
    fpga.inject_input(Key.K1, InputType.DOWN)
    rt.step(t)
    for _ in range(2 * last + 4):
        if screen.index <= 0:
            break
        t += step_ms
        rt.step(t)
    fpga.inject_input(Key.K1, InputType.UP)
    t += step_ms
    rt.step(t)
    assert screen.index == 0
    rt.close()


def test_exit_confirm_flow(tmp_path, monkeypatch):
    rt, fpga = _rt(tmp_path, monkeypatch)
    rt.boot()
    t = goto_song_select(rt, fpga, 0)
    # K5 按住 200ms -> EXIT_CONFIRM（过场结束后）
    fpga.inject_input(Key.K5, InputType.DOWN)
    rt.step(t)
    t += CONFIG.TIMING.MENU_EXIT_HOLD_MS + 20
    rt.step(t)
    t = settle(rt, t)
    assert rt.sm.state is State.EXIT_CONFIRM
    # 500ms 后 K1~K4 = 退出：只关门，然后 shutdown
    rt.step(t)
    t += CONFIG.TIMING.EXIT_CONFIRM_ARM_DELAY_MS + 50
    fpga.inject_input(Key.K1, InputType.DOWN)
    rt.step(t)
    assert rt.wiping                            # 关门动画中
    assert not rt.shutdown                      # 门还没关上
    t = settle(rt, t, limit_ms=DOOR_MS + 500)
    assert rt.shutdown
    rt.close()


def test_pause_menu_flow(tmp_path, monkeypatch):
    """暂停菜单：K5 长按暂停 → CONTINUE / REPLAY / BACK TO MENU。"""
    rt, fpga = _rt(tmp_path, monkeypatch)
    rt.boot()
    t = goto_song_select(rt, fpga, 0)
    t = goto_song(rt, fpga, t, "testSong")
    rt.step(t)
    rt.step(t + CONFIG.TIMING.PREPARE_MS + 100)
    assert rt.sm.state is State.PLAYING
    t += CONFIG.TIMING.PREPARE_MS + 200

    # K5 按住 600ms -> PAUSE；暂停期间 Game Time 冻结
    fpga.inject_input(Key.K5, InputType.DOWN)
    fpga.advance(600)
    rt.step(t + 100)
    assert rt.sm.state is State.PAUSE
    frozen = fpga.game_tick
    fpga.advance(5000)
    rt.step(t + 150)
    assert fpga.game_tick == frozen

    # CONTINUE（默认选项，K2 确认）
    fpga.inject_input(Key.K2, InputType.DOWN)
    fpga.inject_input(Key.K2, InputType.UP)
    rt.step(t + 200)
    assert rt.sm.state is State.PLAYING
    assert rt.session.state == GameSession.PLAYING

    # 再次暂停 -> REPLAY（过场：关门 -> 重建 Session -> 开门）
    fpga.inject_input(Key.K5, InputType.DOWN)
    fpga.advance(600)
    rt.step(t + 300)
    assert rt.sm.state is State.PAUSE
    fpga.inject_input(Key.K4, InputType.DOWN)
    fpga.inject_input(Key.K4, InputType.UP)
    rt.step(t + 400)
    assert rt.sm.screen.index == 1
    fpga.inject_input(Key.K2, InputType.DOWN)
    fpga.inject_input(Key.K2, InputType.UP)
    t = settle(rt, t + 500)
    assert rt.sm.state is State.GAME_PREPARE
    assert rt.session.pure == 0
    rt.step(t)
    rt.step(t + CONFIG.TIMING.PREPARE_MS + 100)
    assert rt.sm.state is State.PLAYING
    t += CONFIG.TIMING.PREPARE_MS + 200

    # 再次暂停 -> BACK TO MENU
    fpga.inject_input(Key.K5, InputType.DOWN)
    fpga.advance(600)
    rt.step(t + 100)
    assert rt.sm.state is State.PAUSE
    for _ in range(2):
        fpga.inject_input(Key.K4, InputType.DOWN)
        fpga.inject_input(Key.K4, InputType.UP)
        rt.step(t + 200)
    assert rt.sm.screen.index == 2
    fpga.inject_input(Key.K2, InputType.DOWN)
    fpga.inject_input(Key.K2, InputType.UP)
    t = settle(rt, t + 300)
    assert rt.sm.state is State.SONG_SELECT
    assert rt.session is None
    rt.close()
