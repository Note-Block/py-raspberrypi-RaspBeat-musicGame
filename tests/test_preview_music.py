"""预览音乐：预览点到曲终 -> 整曲循环；切歌防抖；同曲不重播。"""
from config import CONFIG, ms_to_tick
from content.models import AudioEvent
from audio.preview_music import PreviewPlan, PreviewMusicPlayer
from hardware.fpga_events import FpgaStatus
from hardware.fpga_link import FakeFpgaLink

T = ms_to_tick


def _events(seconds):
    return [AudioEvent(target_time=T(int(s * 1000)), voice_id=i % 8, midi_note=60,
                       duration=T(200), sequence=i)
            for i, s in enumerate(seconds)]


def _status(fpga, horizon=0):
    return FpgaStatus(game_tick=fpga.game_tick, audio_horizon=horizon)


def _plan(total_s=10, start_s=4, seconds=(1, 2, 3, 5, 6, 9)):
    return PreviewPlan(_events(seconds), T(total_s * 1000), T(start_s * 1000))


def test_plan_phase0_starts_at_preview_point():
    plan = _plan()
    # 第 1 遍只包含预览点(4s)之后的音符：5,6,9s -> 相对 1,2,5s
    assert [round(e.target_time / T(1000), 3) for e in plan.first_events] == [5, 6, 9]
    assert plan.first_duration == T(6000)


def test_player_first_pass_then_whole_song_loop():
    fpga = FakeFpgaLink()
    plans = {"S": _plan()}
    p = PreviewMusicPlayer(fpga, plans)
    p.select("S", now_ms=0)
    p.update(CONFIG.TIMING.PREVIEW_SWITCH_DEBOUNCE_MS, _status(fpga))
    assert p.active and p.song_id == "S"

    # 第 1 遍：只摊平阶段 0 与下一循环的事件
    p._ensure_events(T(7000))
    times = [round(e.target_time / T(1000), 3) for e in p.events]
    # 阶段0：5,6,9s 平移 -4s -> 1,2,5s；阶段1：整曲平移 +6s -> 7,8,9,11,12,15s
    assert times[:3] == [1.0, 2.0, 5.0]
    assert 7.0 in times and 8.0 in times


def test_plan_with_preview_start_zero_is_whole_song_loop():
    """RANDOM：preview_start=0 -> 等价整曲循环。"""
    plan = PreviewPlan(_events((1, 2, 3)), T(5000), 0)
    assert [e.target_time for e in plan.first_events] == [T(1000), T(2000), T(3000)]
    assert plan.first_duration == T(5000)


def test_debounce_keeps_playing_old_song():
    fpga = FakeFpgaLink()
    plans = {"A": _plan(), "B": _plan(), "C": _plan()}
    p = PreviewMusicPlayer(fpga, plans)
    p.select("A", now_ms=0)
    p.update(CONFIG.TIMING.PREVIEW_SWITCH_DEBOUNCE_MS, _status(fpga))
    assert p.song_id == "A"

    # 100ms 时切 B，再 100ms 时切 C：整个过程仍在播 A
    p.select("B", now_ms=300)
    p.update(350, _status(fpga))
    assert p.song_id == "A"
    p.select("C", now_ms=400)
    p.update(450, _status(fpga))
    assert p.song_id == "A"          # 防抖被重置，旧歌继续播
    # 稳定 200ms 后才切到 C
    p.update(400 + CONFIG.TIMING.PREVIEW_SWITCH_DEBOUNCE_MS, _status(fpga))
    assert p.song_id == "C"


def test_selecting_current_song_does_not_restart():
    fpga = FakeFpgaLink()
    p = PreviewMusicPlayer(fpga, {"A": _plan()})
    p.select("A", now_ms=0)
    p.update(CONFIG.TIMING.PREVIEW_SWITCH_DEBOUNCE_MS, _status(fpga))
    assert p.song_id == "A"
    p._ensure_events(T(7000))
    phase = p._phase
    count = len(p.events)
    p.select("A", now_ms=1000)
    p.update(1000 + CONFIG.TIMING.PREVIEW_SWITCH_DEBOUNCE_MS, _status(fpga))
    assert p.song_id == "A"
    assert p._phase == phase         # 没有重新开始
    assert len(p.events) == count    # 事件表没有重建


def test_stop_cancels_pending_and_silences():
    fpga = FakeFpgaLink()
    p = PreviewMusicPlayer(fpga, {"A": _plan()})
    p.select("A", now_ms=0)
    p.stop()
    p.update(1000, _status(fpga))
    assert not p.active
    assert fpga._audio_sent == []


def test_mute_advances_without_sending():
    fpga = FakeFpgaLink()
    p = PreviewMusicPlayer(fpga, {"A": _plan()}, mute=True)
    p.select("A", now_ms=0)
    p.update(CONFIG.TIMING.PREVIEW_SWITCH_DEBOUNCE_MS, _status(fpga))
    assert p.active
    assert fpga._audio_sent == []
    assert p.cursor > 0
