"""Milestone 01 测试：enum 值稳定、dataclass 默认状态、tick/ms 换算。"""
from content.models import (
    AudioEvent, ChartNote, GameResult, Grade, InputEvent, InputType, JudgmentKind,
    JudgmentType, JudgmentUnit, Key, LifeState, MusicNote, NoteType, SongMeta,
    State, Status, TempoMap, VisualState,
)
from config import ms_to_tick, tick_to_ms, CONFIG


def test_enum_values_stable():
    assert Key.K1.value == 1 and Key.K5.value == 5
    assert InputType.DOWN.value == 1 and InputType.UP.value == 2
    assert {NoteType.SINGLE, NoteType.LONG} == set(NoteType)
    assert {JudgmentType.PURE, JudgmentType.FAR, JudgmentType.LOST} == set(JudgmentType)
    assert {Grade.S, Grade.A, Grade.B, Grade.C, Grade.D} == set(Grade)
    assert {Status.P, Status.F, Status.C, Status.L} == set(Status)
    assert len(list(State)) == 10


def test_chart_note_defaults():
    note = ChartNote(note_id=1, lane=2, type=NoteType.LONG, head_time=100, tail_time=200)
    assert note.tail_time == 200
    assert note.head_judgment_state is None
    assert note.life_state is LifeState.ACTIVE
    assert note.visual_state is VisualState.ACTIVE


def test_judgment_unit_defaults():
    unit = JudgmentUnit(unit_id=7, note_id=3, lane=4, kind=JudgmentKind.HEAD, target_time=5000)
    assert unit.judgment_state is None
    assert unit.matched_input_timestamp is None


def test_game_result_total_judgments():
    r = GameResult(song_id="x", score=1000, grade=Grade.S, status=Status.P,
                   pure=10, far=0, lost=0, accuracy=100.0, max_combo=10,
                   health_history=(), completed_at="2026-01-01T00:00:00")
    assert r.total_judgments == 10


def test_tick_ms_conversion():
    assert ms_to_tick(1000) == 10000
    assert ms_to_tick(25) == 250
    assert ms_to_tick(1) == 10
    assert tick_to_ms(10000) == 1000.0
    assert tick_to_ms(250) == 25.0
    assert CONFIG.TIMING.TICKS_PER_SEC == 10000


def test_tempo_map_single_tempo():
    tm = TempoMap(ticks_per_beat=96, tempo_events=[(0, 500000)], total_ticks=96 * 60)
    # 500000 us/beat = 120 BPM，1 beat = 500ms
    assert abs(tm.first_bpm - 120.0) < 1e-9
    assert abs(tm.tick_to_ms(0)) < 1e-9
    assert abs(tm.tick_to_ms(96) - 500.0) < 1e-6
    assert abs(tm.total_ms - 30000.0) < 1e-3


def test_tempo_map_multiple_tempo():
    # 96 tpq；0~96 tick @ 120BPM(500ms)，96~192 tick @ 240BPM(250ms)
    tm = TempoMap(ticks_per_beat=96, tempo_events=[(0, 500000), (96, 250000)], total_ticks=192)
    assert abs(tm.tick_to_ms(96) - 500.0) < 1e-6
    assert abs(tm.tick_to_ms(192) - 750.0) < 1e-6
    assert abs(tm.first_bpm - 120.0) < 1e-9
