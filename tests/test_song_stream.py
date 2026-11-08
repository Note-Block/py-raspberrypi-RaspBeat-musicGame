"""SongStreamPlayer：单遍音乐流（skip 偏移 / 跨界截断 / 结束判定 / 暂停打断 / 限流）。"""
from config import CONFIG, ms_to_tick
from content.models import AudioEvent
from audio.song_stream import SongStreamPlayer
from hardware.fpga_link import FakeFpgaLink

T = ms_to_tick


def _ev(target_ms, dur_ms=100, voice=0, note=60, seq=0):
    return AudioEvent(target_time=T(target_ms), voice_id=voice, midi_note=note,
                      duration=T(dur_ms), sequence=seq)


def _status(fpga):
    return fpga.poll()[1]


def test_skip_drops_past_and_truncates_cross_boundary():
    fpga = FakeFpgaLink()
    p = SongStreamPlayer(fpga)
    events = [
        _ev(500, 100, seq=0),        # 完全在 skip 前：丢弃
        _ev(2500, 1000, seq=1),      # 跨界：2.5s~3.5s，skip 3s -> 从 0 续响 0.5s
        _ev(3500, 100, seq=2),       # -> 0.5s 处
        _ev(5000, 100, seq=3),       # -> 2s 处
    ]
    p.start(events, total_tick=T(10000), skip_tick=T(3000))
    assert len(p.events) == 3
    assert p.events[0].target_time == 0
    assert p.events[0].duration == T(500)
    assert p.events[1].target_time == T(500)
    assert p.events[2].target_time == T(2000)
    assert p.end_tick == T(7000)     # max(total-skip, last end) = 10s-3s


def test_finished_after_cursor_exhausted_and_time_past_end():
    fpga = FakeFpgaLink()
    p = SongStreamPlayer(fpga)
    p.start([_ev(1000), _ev(1500)], total_tick=T(3000))
    p.update(0, _status(fpga))       # 预装 lookahead
    assert not p.finished
    assert len(p.events) == 2
    # 游标耗尽但时间未到：不 finished
    p.update(T(1600), _status(fpga))
    assert not p.finished
    fpga.game_tick = T(3100)
    p.update(T(3100), _status(fpga))
    assert p.finished


def test_mute_advances_cursor_without_sending():
    fpga = FakeFpgaLink()
    p = SongStreamPlayer(fpga, mute=True)
    p.start([_ev(500), _ev(800)], total_tick=T(2000))
    p.update(0, _status(fpga))
    assert fpga._audio_sent == []
    assert p.cursor == 2


def test_max_batch_cap():
    fpga = FakeFpgaLink()
    p = SongStreamPlayer(fpga)
    p.start([_ev(100 + i) for i in range(200)], total_tick=T(5000))
    p.update(0, _status(fpga))
    assert len(fpga._audio_sent) <= CONFIG.TIMING.AUDIO_MAX_EVENTS_PER_FRAME
    assert len(fpga._audio_sent) == CONFIG.TIMING.AUDIO_MAX_EVENTS_PER_FRAME


def test_interrupt_rewinds_to_unstarted_events():
    fpga = FakeFpgaLink()
    p = SongStreamPlayer(fpga)
    p.start([_ev(1000, seq=0), _ev(2000, seq=1), _ev(3000, seq=2)], total_tick=T(5000))
    p.update(0, _status(fpga))
    assert p.cursor == 3
    p.interrupt(T(1500))
    assert p.cursor == 1          # 只保留 2000/3000 未开始事件
    # 恢复后重发（clear 后 horizon 归零，低水位触发）
    p.update(T(1600), _status(fpga))
    assert len(fpga._audio_sent) == 2


def test_reanchor_resumes_sounding_notes_without_gap():
    """暂停返回菜单：正在发声的音符以 tick 为锚点截断续响，无断口。"""
    fpga = FakeFpgaLink()
    p = SongStreamPlayer(fpga)
    # 100ms 音符在 800ms 开始、持续 500ms（1500ms 时仍发声）；2000/3000 后续
    p.start([_ev(800, 1000, seq=0), _ev(2000, 100, seq=1), _ev(3000, 100, seq=2)],
            total_tick=T(5000))
    p.update(0, _status(fpga))
    p.interrupt(T(1500))          # 暂停：清队列（正在发声的音符被静音）
    assert fpga._audio_sent == []

    p.reanchor(T(1500))           # 接管：正在发声的音符立即重发（剩余 300ms）
    assert len(fpga._audio_sent) == 1
    e = fpga._audio_sent[0]
    assert e.target_time == T(1500)
    assert e.duration == T(300)
    assert p.cursor == 1          # resume 已发出，游标指向下一个未来事件

    # 续播：后续事件正常 feed（2000/3000 均在 1600+3000 的 lookahead 内）
    p.update(T(1600), _status(fpga))
    assert p.cursor == 3


def test_preload_holds_back_tick0_until_flush_start():
    """准备期不发「开局即响」的事件：由 flush_start 在 start_game 后补发。"""
    fpga = FakeFpgaLink()
    p = SongStreamPlayer(fpga)
    p.start([_ev(0, 300, seq=0), _ev(500, 100, seq=1), _ev(800, 100, seq=2)],
            total_tick=T(3000))
    p.preload(_status(fpga))
    assert fpga._audio_sent == []          # tick=0 事件挡在最前，整批延后
    assert p.cursor == 0
    p.flush_start(_status(fpga))
    sent = fpga._audio_sent
    assert len(sent) == 3                  # 开局补发 0/500/800 三事件
    assert sent[0].target_time == 0 and sent[0].duration == T(300)
    assert p.cursor == 3


def test_preload_without_tick0_sends_lookahead():
    """无 tick=0 事件（普通开局）：preload 正常预装 lookahead。"""
    fpga = FakeFpgaLink()
    p = SongStreamPlayer(fpga)
    p.start([_ev(500, 100, seq=0), _ev(800, 100, seq=1)], total_tick=T(3000))
    p.preload(_status(fpga))
    assert [e.target_time for e in fpga._audio_sent] == [T(500), T(800)]
    assert p.cursor == 2
    p.flush_start(_status(fpga))           # 无补发
    assert len(fpga._audio_sent) == 2

