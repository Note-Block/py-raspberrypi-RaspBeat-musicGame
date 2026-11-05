"""Runtime 集成测试：完整状态机流转（FakeFpgaLink + FakeDisplay）。"""
from config import CONFIG
from content.models import InputType, Key, State
from core.runtime import Runtime
from gameplay.game_session import GameSession
from hardware.display_i2c import FakeDisplay
from hardware.fpga_link import FakeFpgaLink
from storage.grade_store import GradeStore


def test_full_state_flow(tmp_path, monkeypatch):
    monkeypatch.setattr("core.runtime.save_screenshot", lambda fb, song_id: None)
    fpga = FakeFpgaLink()
    rt = Runtime(fpga, FakeDisplay(), grade_store=GradeStore(tmp_path / "grade.json"))
    rt.boot()
    assert rt.sm.state is State.TITLE
    assert "testSong" in rt.catalog.song_ids

    # TITLE 任意键 -> SONG_SELECT
    fpga.inject_input(Key.K1, InputType.DOWN)
    rt.step(0)
    assert rt.sm.state is State.SONG_SELECT

    # 往下移动到 testSong 并确认 -> GAME_PREPARE（K4 = 往下）
    screen = rt.sm.screen
    target = screen.entries.index("testSong")
    for _ in range(target):  # 从 RANDOM(index 0) 往下到 testSong
        fpga.inject_input(Key.K4, InputType.DOWN)
        rt.step(0)
    fpga.inject_input(Key.K2, InputType.DOWN)
    rt.step(0)
    assert rt.sm.state is State.GAME_PREPARE
    assert rt.session is not None

    # 3s 准备 -> PLAYING
    rt.step(0)
    rt.step(3000)
    assert rt.sm.state is State.PLAYING

    # 快进过整首歌（无输入，全部自动 LOST）-> 血量归零直接失败
    # 关卡结束先关门（DOOR.DURATION_MS），门关好后进入 RESULT 并开门
    fpga.advance(40000)
    rt.step(4000)
    assert rt.sm.state is State.PLAYING          # 关门动画中，尚未进入结算
    rt.step(4000 + CONFIG.DOOR.DURATION_MS + 100)
    assert rt.sm.state is State.RESULT
    assert rt.current_result is not None
    assert rt.current_result.song_id == "testSong"
    assert rt.current_result.status.value == "L"  # 无输入全 LOST，血量归零
    assert rt.door.animating                      # 结算界面开门动画进行中
    rt.close()


def test_song_select_navigation_bounds(tmp_path):
    fpga = FakeFpgaLink()
    rt = Runtime(fpga, FakeDisplay(), grade_store=GradeStore(tmp_path / "grade.json"))
    rt.boot()
    fpga.inject_input(Key.K1, InputType.DOWN)
    rt.step(0)
    assert rt.sm.state is State.SONG_SELECT
    screen = rt.sm.screen
    # 只有 RANDOM + testSong 两项；到边界不越界（K4 往下、K1 往上）
    for _ in range(5):
        fpga.inject_input(Key.K4, InputType.DOWN)
        rt.step(0)
    assert 0 <= screen.index < len(screen.entries)
    assert screen.index == len(screen.entries) - 1
    for _ in range(10):
        fpga.inject_input(Key.K1, InputType.DOWN)
        rt.step(0)
    assert screen.index == 0
    rt.close()


def test_pause_menu_flow(tmp_path, monkeypatch):
    """暂停菜单：K5 长按暂停 → CONTINUE / REPLAY / BACK TO MENU。"""
    monkeypatch.setattr("core.runtime.save_screenshot", lambda fb, song_id: None)
    fpga = FakeFpgaLink()
    rt = Runtime(fpga, FakeDisplay(), grade_store=GradeStore(tmp_path / "grade.json"))
    rt.boot()
    fpga.inject_input(Key.K1, InputType.DOWN)
    rt.step(0)
    screen = rt.sm.screen
    target = screen.entries.index("testSong")
    for _ in range(target):
        fpga.inject_input(Key.K1, InputType.DOWN)
        rt.step(0)
    fpga.inject_input(Key.K2, InputType.DOWN)
    rt.step(0)
    rt.step(0)
    rt.step(3000)
    assert rt.sm.state is State.PLAYING

    # K5 按住 600ms -> PAUSE；暂停期间 Game Time 冻结
    fpga.inject_input(Key.K5, InputType.DOWN)     # event at game_tick=0
    fpga.advance(600)
    rt.step(600)
    assert rt.sm.state is State.PAUSE
    frozen = fpga.game_tick
    fpga.advance(5000)
    rt.step(650)
    assert fpga.game_tick == frozen               # Game Time 不推进

    # CONTINUE（默认选项，K2 确认；按下+释放）
    fpga.inject_input(Key.K2, InputType.DOWN)
    fpga.inject_input(Key.K2, InputType.UP)
    rt.step(700)
    assert rt.sm.state is State.PLAYING
    assert rt.session.state == GameSession.PLAYING

    # 再次暂停 -> REPLAY：新 Session 状态清零，重新 3s 准备
    fpga.inject_input(Key.K5, InputType.DOWN)
    fpga.advance(600)
    rt.step(900)
    assert rt.sm.state is State.PAUSE
    fpga.inject_input(Key.K4, InputType.DOWN)     # 下移选择 REPLAY
    fpga.inject_input(Key.K4, InputType.UP)
    rt.step(1000)
    assert rt.sm.screen.index == 1
    fpga.inject_input(Key.K2, InputType.DOWN)     # 确认 REPLAY
    fpga.inject_input(Key.K2, InputType.UP)
    rt.step(1100)
    assert rt.sm.state is State.GAME_PREPARE      # 进入准备态（先关门动画，旧 Session 保留）
    d = CONFIG.DOOR.DURATION_MS
    rt.step(1200)                                 # 开始关门动画
    assert rt.door.animating
    rt.step(1200 + d + 100)                       # 门关好：停止旧 Session、重建并开门
    assert rt.session.pure == 0 and rt.session.state == GameSession.PREPARE
    assert rt.door.animating                      # 开门动画进行中
    rt.step(1300 + d + 100)
    rt.step(1300 + d + 100 + 3200)                # 重新经历 3s 准备
    assert rt.sm.state is State.PLAYING

    # 再次暂停 -> BACK TO MENU
    fpga.inject_input(Key.K5, InputType.DOWN)
    fpga.advance(600)
    rt.step(1300 + d + 100 + 3400)
    assert rt.sm.state is State.PAUSE
    fpga.inject_input(Key.K4, InputType.DOWN)
    fpga.inject_input(Key.K4, InputType.UP)
    rt.step(1300 + d + 100 + 3500)
    fpga.inject_input(Key.K4, InputType.DOWN)
    fpga.inject_input(Key.K4, InputType.UP)
    rt.step(1300 + d + 100 + 3600)
    assert rt.sm.screen.index == 2
    fpga.inject_input(Key.K2, InputType.DOWN)
    fpga.inject_input(Key.K2, InputType.UP)
    rt.step(1300 + d + 100 + 3700)
    assert rt.sm.state is State.SONG_SELECT
    assert rt.session is None
    rt.close()
