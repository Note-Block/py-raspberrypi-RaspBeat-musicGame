"""GameSession 集成测试（FakeFpgaLink，无真实硬件）。"""
from pathlib import Path

from config import ms_to_tick
from content.models import (
    ChartNote, InputType, JudgmentType, Key, NoteType, SongMeta, SongPackage, TempoMap,
)
from core.game_clock import GameClock
from gameplay.game_session import GameSession
from hardware.fpga_link import FakeFpgaLink

T = ms_to_tick


def make_pkg(notes):
    meta = SongMeta(
        song_id="t", title="Test", artist="A", chart_author="C",
        preview_start_ms=0, preview_end_ms=1000,
        midi_path=Path("x.mid"), json_path=Path("x.json"), cover_path=Path("x.png"),
    )
    tm = TempoMap(ticks_per_beat=96, tempo_events=[(0, 500000)], total_ticks=96 * 4)
    return SongPackage(meta=meta, tempo_map=tm, music_notes=(), chart_notes=tuple(notes), bpm=120.0)


def new_session(notes):
    fpga = FakeFpgaLink()
    clock = GameClock()
    sess = GameSession(make_pkg(notes), fpga, clock)
    sess.prepare()
    sess.start_playing()
    return sess, fpga, clock


def test_single_pure():
    sess, fpga, _ = new_session([ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000))])
    fpga.advance(1000)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(1000))
    sess.tick()
    assert sess.pure == 1
    assert sess.health.value == 72
    assert sess.combo.current == 1
    result = sess.finish("2026-01-01T00:00:00")
    assert result.score == 1000
    assert result.status.value == "P"


def test_single_far():
    sess, fpga, _ = new_session([ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000))])
    fpga.advance(1050)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(1050))
    sess.tick()
    assert sess.far == 1
    assert sess.pure == 0


def test_single_auto_lost():
    sess, fpga, _ = new_session([ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000))])
    fpga.advance(1110)  # +110ms 未按
    sess.tick()
    assert sess.lost == 1
    assert sess.health.value == 60


def test_long_head_tail_pure():
    sess, fpga, _ = new_session([
        ChartNote(note_id=0, lane=1, type=NoteType.LONG, head_time=T(1000), tail_time=T(2000))
    ])
    fpga.advance(1000)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(1000))
    sess.tick()
    assert sess.pure == 1  # Head
    fpga.advance(1000)
    fpga.inject_input(Key.K1, InputType.UP, game_tick=T(2000))
    sess.tick()
    assert sess.pure == 2  # Head + Tail


def test_long_head_lost_forces_tail_lost():
    sess, fpga, _ = new_session([
        ChartNote(note_id=0, lane=1, type=NoteType.LONG, head_time=T(1000), tail_time=T(2000))
    ])
    fpga.advance(1110)  # Head 超过 +100ms
    sess.tick()
    assert sess.lost == 2  # Head LOST + Tail LOST
    assert sess.health.value == 50  # 70 - 20


def test_early_down_ignored():
    sess, fpga, _ = new_session([ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000))])
    fpga.advance(800)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(800))  # -200ms，过早忽略
    sess.tick()
    assert sess.pure == 0 and sess.lost == 0 and sess.far == 0
