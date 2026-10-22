"""Runtime 集成测试：完整状态机流转（FakeFpgaLink + FakeDisplay）。"""
from config import CONFIG
from content.models import InputType, Key, State
from core.runtime import Runtime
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

    # 前进到 testSong 并确认 -> GAME_PREPARE
    screen = rt.sm.screen
    target = screen.entries.index("testSong")
    for _ in range(target):  # 从 RANDOM(index 0) 前进到 testSong
        fpga.inject_input(Key.K1, InputType.DOWN)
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
    # 只有 RANDOM + testSong 两项；到边界不越界
    for _ in range(5):
        fpga.inject_input(Key.K1, InputType.DOWN)
        rt.step(0)
    assert 0 <= screen.index < len(screen.entries)
    for _ in range(10):
        fpga.inject_input(Key.K4, InputType.DOWN)
        rt.step(0)
    assert screen.index == 0
    rt.close()
