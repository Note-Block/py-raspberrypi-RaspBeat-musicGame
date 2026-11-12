"""Milestone 02 测试：MIDI/谱面/元数据/验证/目录扫描。"""
import json
from pathlib import Path

import pytest

from config import CONFIG
from content.chart_parser import parse_chart
from content.midi_parser import parse_fl_channel, parse_midi
from content.models import NoteType
from content.song_catalog import build_catalog
from content.song_loader import load_song
from content.validator import validate_chart, validate_cover_png, validate_grade_json, validate_json

SONG_DIR = Path(__file__).resolve().parent.parent / "song"
TESTSONG = SONG_DIR / "testSong"


def test_parse_testsong():
    r = parse_midi(TESTSONG / "testSong.mid")
    assert abs(r.tempo_map.first_bpm - 180.0) < 0.01
    assert abs(r.tempo_map.total_ms - 23333.31) < 0.5
    assert len(r.music_notes) == 594
    assert len(r.chart_notes_raw) == 161


def test_chart_single_long_by_track():
    # FL channel 10 -> 单键，11 -> 长键
    r = parse_midi(TESTSONG / "testSong.mid")
    chart = parse_chart(r.chart_notes_raw, r.tempo_map)
    singles = [c for c in chart if c.type is NoteType.SINGLE]
    longs = [c for c in chart if c.type is NoteType.LONG]
    assert len(singles) == 137
    assert len(longs) == 24
    assert all(c.tail_time is None for c in singles)
    assert all(c.tail_time is not None and c.tail_time > c.head_time for c in longs)


def test_chart_lane_mapping():
    r = parse_midi(TESTSONG / "testSong.mid")
    chart = parse_chart(r.chart_notes_raw, r.tempo_map)
    # 音高 10->lane4, 11->lane3, 12->lane2, 13->lane1（所有谱面音符都映射）
    lanes = set(c.lane for c in chart)
    assert lanes == {1, 2, 3, 4}


def test_parse_fl_channel():
    # FL 导出 track name 严格为 "乐器名称 + 空格 + FL channel ID"
    assert parse_fl_channel("3x Osc 1") == 1
    assert parse_fl_channel("3x Osc 10") == 10
    assert parse_fl_channel("3x Osc 11") == 11
    assert parse_fl_channel("FL Keys 1") == 1
    assert parse_fl_channel("") == -1
    assert parse_fl_channel("Lead") == -1


def _write_track_test_midi(path: Path) -> None:
    """构造测试 MIDI：track1-5 音乐、track10 单键(音高9)、track11 长键(音高10)、
    track12 其他（应被忽略）。"""
    import mido
    mid = mido.MidiFile(ticks_per_beat=96)
    for ch in range(1, 6):
        track = mido.MidiTrack()
        track.append(mido.MetaMessage("track_name", name=f"3x Osc {ch}", time=0))
        track.append(mido.Message("note_on", note=ch - 1, velocity=64, time=0))
        track.append(mido.Message("note_off", note=ch - 1, velocity=0, time=96))
        mid.tracks.append(track)
    track10 = mido.MidiTrack()
    track10.append(mido.MetaMessage("track_name", name="FL Keys 10", time=0))
    track10.append(mido.Message("note_on", note=9, velocity=64, time=0))
    track10.append(mido.Message("note_off", note=9, velocity=0, time=96))
    mid.tracks.append(track10)
    track11 = mido.MidiTrack()
    track11.append(mido.MetaMessage("track_name", name="FL Keys 11", time=0))
    track11.append(mido.Message("note_on", note=10, velocity=64, time=0))
    track11.append(mido.Message("note_off", note=10, velocity=0, time=96))
    mid.tracks.append(track11)
    other = mido.MidiTrack()
    other.append(mido.MetaMessage("track_name", name="Other 12", time=0))
    other.append(mido.Message("note_on", note=60, velocity=64, time=0))
    other.append(mido.Message("note_off", note=60, velocity=0, time=96))
    mid.tracks.append(other)
    mid.save(path)


def test_track_based_separation(tmp_path):
    # 现场构造测试 MIDI（原 midtracktest.mid 已清理）：
    # track1-5 音乐、track10 单键(音高9非法)、track11 长键(音高10)、其余忽略
    midi_path = tmp_path / "track_test.mid"
    _write_track_test_midi(midi_path)

    r = parse_midi(midi_path)
    assert len(r.music_notes) == 5
    # 音乐轨道 +12 补偿
    assert sorted(mn.midi_note for mn in r.music_notes) == [12, 13, 14, 15, 16]
    assert len(r.chart_notes_raw) == 1
    assert r.chart_notes_raw[0].fl_channel == 11
    assert r.chart_notes_raw[0].pitch == 10
    # track10 音高 9 非法
    assert len(r.chart_pitch_errors) == 1
    assert r.chart_pitch_errors[0].fl_channel == 10
    assert r.chart_pitch_errors[0].pitch == 9


def test_parse_midi_full_plays_all_tracks(tmp_path):
    """完整试听：所有轨道都作为音乐（含谱面/其他轨），音高保留 +12。"""
    from content.midi_parser import parse_midi_full
    midi_path = tmp_path / "track_test.mid"
    _write_track_test_midi(midi_path)
    tempo_map, notes = parse_midi_full(midi_path)
    # 5 音乐 + 1 track10 + 1 track11 + 1 track12 = 8
    assert len(notes) == 8
    assert sorted(n.midi_note for n in notes) == [12, 13, 14, 15, 16, 21, 22, 72]
    assert tempo_map.total_ms > 0


def test_load_testsong_valid():
    result = load_song("testSong")
    assert result.is_valid
    assert result.package is not None
    assert result.package.song_id == "testSong"
    assert result.package.meta.title == "Glory Max : Test Song"
    assert result.package.bpm == 180.00018000018
    assert len(result.package.music_notes) == 594
    assert len(result.package.chart_notes) == 161


def test_catalog_contains_testsong():
    catalog = build_catalog()
    assert "testSong" in catalog.song_ids
    assert catalog.errors == []
    assert catalog.get("testSong") is not None
    pkg = catalog.pick_random(rng=__import__("random").Random(0))
    assert pkg is not None and pkg.song_id in catalog.song_ids


# ---- validator ----

def test_validate_missing_files(tmp_path):
    from content.validator import validate_cover_png, validate_json
    missing = tmp_path / "missing.png"
    errs = validate_cover_png(missing)
    assert any(e.error_code == "PNG_MISSING" for e in errs)
    errs = validate_json(tmp_path / "x.json", 1000.0)
    assert any(e.error_code == "JSON_MISSING" for e in errs)


def test_validate_json_syntax_error(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{ not json", encoding="utf-8")
    errs = validate_json(p, 1000.0)
    assert any(e.error_code == "JSON_SYNTAX" for e in errs)


def test_validate_json_preview_range(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({
        "title": "T", "artist": "A", "chart_author": "C",
        "preview_start_ms": 500, "preview_end_ms": 400,
    }), encoding="utf-8")
    errs = validate_json(p, 1000.0)
    assert any(e.error_code == "JSON_PREVIEW_RANGE" for e in errs)


def test_validate_json_preview_exceed(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({
        "title": "T", "artist": "A", "chart_author": "C",
        "preview_start_ms": 0, "preview_end_ms": 5000,
    }), encoding="utf-8")
    errs = validate_json(p, 1000.0)
    assert any(e.error_code == "JSON_PREVIEW_EXCEED" for e in errs)


def test_validate_png_gray(tmp_path):
    from PIL import Image
    p = tmp_path / "gray.png"
    Image.new("L", (4, 4), 128).save(p)
    errs = validate_cover_png(p)
    assert any(e.error_code == "PNG_NOT_1BIT" for e in errs)


def test_validate_chart_overlap():
    from content.models import ChartNote
    notes = [
        ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=1000),
        ChartNote(note_id=1, lane=1, type=NoteType.SINGLE, head_time=1000),
    ]
    errs = validate_chart(notes)
    assert any(e.error_code == "CHART_OVERLAP" for e in errs)


def test_validate_chart_long_tail():
    from content.models import ChartNote
    notes = [ChartNote(note_id=0, lane=1, type=NoteType.LONG, head_time=1000, tail_time=1000)]
    errs = validate_chart(notes)
    assert any(e.error_code == "CHART_LONG_TAIL" for e in errs)


def test_validate_grade_json_consistency(tmp_path):
    p = tmp_path / "grade.json"
    p.write_text(json.dumps({"s": {"best_score": 800, "best_status": "P"}}), encoding="utf-8")
    errs = validate_grade_json(p)
    assert any(e.error_code == "GRADE_P_INCONSISTENT" for e in errs)


# ---- track9 中场休息解析与校验 ----


def _write_midi(tmp_path, break_on, break_dur_beats, key_times_beats, key_dur_beats=1):
    """构造测试 MIDI：音乐轨 + track10 谱面 + track9 休息。120BPM，480tick/拍。"""
    import mido
    mid = mido.MidiFile(ticks_per_beat=480)
    t_music = mido.MidiTrack(); t_music.name = "3x Osc 1"
    t_music.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
    t_music.append(mido.Message("note_on", channel=0, note=60, velocity=100, time=0))
    t_music.append(mido.Message("note_off", channel=0, note=60, velocity=0, time=480 * 4))
    t_music.append(mido.MetaMessage("end_of_track", time=0))
    t_keys = mido.MidiTrack(); t_keys.name = "Keys 10"
    t = 0
    for kb in key_times_beats:
        t_keys.append(mido.Message("note_on", channel=9, note=10, velocity=100, time=480 * kb - t))
        t = 480 * kb
        t_keys.append(mido.Message("note_off", channel=9, note=10, velocity=0, time=480 * key_dur_beats))
        t += 480 * key_dur_beats
    t_keys.append(mido.MetaMessage("end_of_track", time=0))
    t_break = mido.MidiTrack(); t_break.name = "Break 9"
    t_break.append(mido.Message("note_on", channel=8, note=42, velocity=100, time=480 * break_on))
    t_break.append(mido.Message("note_off", channel=8, note=42, velocity=0, time=480 * break_dur_beats))
    t_break.append(mido.MetaMessage("end_of_track", time=0))
    mid.tracks = [t_music, t_keys, t_break]
    p = tmp_path / "b.mid"
    mid.save(str(p))
    return p


def test_track9_valid_break_parsed(tmp_path):
    from content.midi_parser import parse_midi
    from content.validator import validate_breaks
    # key 在 3s / 12s；休息 5s~10s（6 拍=3s? 480tick/拍@500ms -> 6拍=3s）
    p = _write_midi(tmp_path, break_on=10, break_dur_beats=6,
                    key_times_beats=[6, 24])
    r = parse_midi(p)
    assert len(r.break_notes) == 1
    errs = validate_breaks(r.break_notes, r.chart_notes_raw, r.tempo_map)
    assert [e.error_code for e in errs] == []


def test_track9_too_short_rejected(tmp_path):
    from content.midi_parser import parse_midi
    from content.validator import validate_breaks
    p = _write_midi(tmp_path, break_on=10, break_dur_beats=4,   # 2s < 3s
                    key_times_beats=[6, 24])
    r = parse_midi(p)
    codes = {e.error_code for e in validate_breaks(r.break_notes, r.chart_notes_raw, r.tempo_map)}
    assert "BREAK_TOO_SHORT" in codes


def test_track9_chart_overlap_rejected(tmp_path):
    from content.midi_parser import parse_midi
    from content.validator import validate_breaks
    # 休息 5s~8s（6 拍=3s），key 在 6s（与休息重叠）
    p = _write_midi(tmp_path, break_on=10, break_dur_beats=6,
                    key_times_beats=[6, 12, 24])
    r = parse_midi(p)
    codes = {e.error_code for e in validate_breaks(r.break_notes, r.chart_notes_raw, r.tempo_map)}
    assert "BREAK_CHART_OVERLAP" in codes


def test_track9_before_first_key_rejected(tmp_path):
    from content.midi_parser import parse_midi
    from content.validator import validate_breaks
    # 休息 2s~6s，第一个 key 在 6s -> 休息在首个 key 之前
    p = _write_midi(tmp_path, break_on=4, break_dur_beats=8,
                    key_times_beats=[12, 24])
    r = parse_midi(p)
    codes = {e.error_code for e in validate_breaks(r.break_notes, r.chart_notes_raw, r.tempo_map)}
    assert "BREAK_BEFORE_FIRST_KEY" in codes
