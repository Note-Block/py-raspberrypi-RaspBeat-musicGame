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


def test_track_based_separation():
    # midtracktest.mid: track1-5 音乐, track10 单键(音高9非法), track11 长键(音高10), 其余忽略
    r = parse_midi(Path(__file__).resolve().parent.parent / "midtracktest.mid")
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
