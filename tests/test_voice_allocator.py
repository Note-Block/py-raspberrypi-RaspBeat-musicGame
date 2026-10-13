"""Milestone 03 测试：Voice 分配器。"""
from audio.music_events import clip_for_preview, sort_notes
from audio.voice_allocator import allocate_voices
from content.models import MusicNote


def mk(start, end, note, source=0, track=0, channel=0):
    return MusicNote(start_time=start, end_time=end, midi_note=note,
                     track_index=track, channel=channel, source_index=source)


def test_single_note_goes_to_voice1():
    events = allocate_voices([mk(1000, 2000, 60, source=0)])
    assert len(events) == 1
    assert events[0].voice_id == 0
    assert events[0].target_time == 1000
    assert events[0].duration == 1000
    assert events[0].midi_note == 60


def test_eight_notes_fill_all_voices():
    events = allocate_voices([mk(1000, 2000, 60 + i, source=i) for i in range(8)])
    assert sorted(e.voice_id for e in events) == list(range(8))


def test_nine_notes_drop_highest():
    events = allocate_voices([mk(1000, 2000, 60 + i, source=i) for i in range(9)])
    assert len(events) == 8
    kept_pitches = sorted(e.midi_note for e in events)
    assert kept_pitches == [60, 61, 62, 63, 64, 65, 66, 67]  # 68 被丢弃


def test_busy_voices_drop_new_note():
    busy = [mk(0, 1000, 60 + i, source=i) for i in range(8)]
    new_note = mk(500, 800, 80, source=8)
    events = allocate_voices(busy + [new_note])
    assert len(events) == 8
    assert all(e.midi_note != 80 for e in events)


def test_voice_reuse_on_exact_end_start():
    events = allocate_voices([mk(0, 100, 60, source=0), mk(100, 200, 62, source=1)])
    assert len(events) == 2
    assert all(e.voice_id == 0 for e in events)


def test_same_pitch_tiebreak_stable():
    notes = [mk(1000, 2000, 60, source=i) for i in range(9)]
    a = allocate_voices(notes)
    b = allocate_voices(notes)
    assert a == b
    assert len(a) == 8
    # 同音高丢弃 source_index 最小的那一个（0）
    assert sorted(e.midi_note for e in a) == [60] * 8


def test_never_more_than_eight_concurrent():
    notes = (
        [mk(0, 100, 60 + i, source=i) for i in range(4)]
        + [mk(50, 150, 70 + i, source=100 + i) for i in range(4)]
        + [mk(100, 200, 80 + i, source=200 + i) for i in range(4)]
    )
    events = allocate_voices(notes)
    assert len(events) == 12
    # 模拟并发占用
    intervals = sorted(
        [(e.target_time, 1, e.voice_id) for e in events]
        + [(e.target_time + e.duration, -1, e.voice_id) for e in events],
        key=lambda x: (x[0], x[1]),
    )
    active = set()
    max_active = 0
    for t, delta, voice in intervals:
        if delta == 1:
            active.add(voice)
        else:
            active.discard(voice)
        max_active = max(max_active, len(active))
    assert max_active <= 8


def test_clip_for_preview():
    from config import ms_to_tick
    notes = [
        mk(ms_to_tick(0), ms_to_tick(1000), 60, source=0),       # 完全在区间前 -> 丢弃
        mk(ms_to_tick(2000), ms_to_tick(5000), 62, source=1),    # 跨越起点 -> 截断
        mk(ms_to_tick(6000), ms_to_tick(8000), 64, source=2),    # 完全在区间内
        mk(ms_to_tick(9000), ms_to_tick(12000), 65, source=3),   # 跨越终点 -> 截断
        mk(ms_to_tick(11000), ms_to_tick(13000), 66, source=4),  # 完全在区间后 -> 丢弃
    ]
    clipped = clip_for_preview(notes, 3000, 10000)
    assert len(clipped) == 3
    assert clipped[0].start_time == ms_to_tick(3000) and clipped[0].end_time == ms_to_tick(5000)
    assert clipped[1].start_time == ms_to_tick(6000) and clipped[1].end_time == ms_to_tick(8000)
    assert clipped[2].start_time == ms_to_tick(9000) and clipped[2].end_time == ms_to_tick(10000)
