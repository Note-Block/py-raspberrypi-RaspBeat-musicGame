"""歌曲加载：根据 song_id 加载 MID/JSON/PNG，解析 + 验证，生成 SongPackage。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from config import CONFIG
from .chart_parser import parse_chart
from .metadata_parser import parse_metadata
from .midi_parser import parse_midi
from .models import ChartNote, MusicNote, SongMeta, SongPackage, TempoMap
from .validator import ErrorType, ValidationError, validate_breaks, validate_chart, validate_chart_pitch, validate_cover_png, validate_json, validate_midi_file


@dataclass
class LoadResult:
    song_id: str
    package: Optional[SongPackage] = None
    errors: List[ValidationError] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return self.package is not None and not any(e.fatal for e in self.errors)


def _song_paths(song_id: str):
    song_dir = CONFIG.PATHS.SONG_DIR / song_id
    return (
        song_dir / f"{song_id}.mid",
        song_dir / f"{song_id}.json",
        song_dir / f"{song_id}.png",
    )


def load_song(song_id: str) -> LoadResult:
    midi_path, json_path, cover_path = _song_paths(song_id)
    errors: List[ValidationError] = []

    for path, typ in ((midi_path, ErrorType.MIDI), (json_path, ErrorType.JSON), (cover_path, ErrorType.PNG)):
        if not path.exists():
            errors.append(ValidationError(
                f"{typ.value}_MISSING", typ, f"{path.name} not found", path
            ))

    if any(e.fatal for e in errors):
        return LoadResult(song_id=song_id, errors=errors)

    # 解析
    try:
        metadata = parse_metadata(json_path)
    except Exception as exc:  # noqa: BLE001
        errors.append(ValidationError("JSON_PARSE", ErrorType.JSON, f"JSON parsing failed: {exc}", json_path))
        return LoadResult(song_id=song_id, errors=errors)

    try:
        midi_result = parse_midi(midi_path)
    except Exception as exc:  # noqa: BLE001
        errors.append(ValidationError("MIDI_PARSE", ErrorType.MIDI, f"MIDI parsing failed: {exc}", midi_path))
        return LoadResult(song_id=song_id, errors=errors)

    chart_notes = parse_chart(midi_result.chart_notes_raw, midi_result.tempo_map)

    # 验证
    errors.extend(validate_midi_file(midi_path))
    errors.extend(validate_json(json_path, midi_result.tempo_map.total_ms))
    errors.extend(validate_cover_png(cover_path))
    errors.extend(validate_chart_pitch(midi_result.chart_pitch_errors))
    errors.extend(validate_chart(chart_notes))
    errors.extend(validate_breaks(midi_result.break_notes, midi_result.chart_notes_raw,
                                  midi_result.tempo_map))

    if any(e.fatal for e in errors):
        return LoadResult(song_id=song_id, errors=errors)

    meta = SongMeta(
        song_id=song_id,
        title=metadata.title,
        artist=metadata.artist,
        chart_author=metadata.chart_author,
        preview_start_ms=metadata.preview_start_ms,
        preview_end_ms=metadata.preview_end_ms,
        midi_path=midi_path,
        json_path=json_path,
        cover_path=cover_path,
    )
    package = SongPackage(
        meta=meta,
        tempo_map=midi_result.tempo_map,
        music_notes=tuple(midi_result.music_notes),
        chart_notes=tuple(chart_notes),
        bpm=midi_result.tempo_map.first_bpm,
        breaks=tuple(midi_result.break_notes),
    )
    return LoadResult(song_id=song_id, package=package, errors=errors)
