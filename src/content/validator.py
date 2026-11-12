"""统一资源验证。输出结构化 ValidationError。

覆盖：歌曲目录 / MIDI / JSON / 封面 PNG / grade.json。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import List, Optional

from PIL import Image

from config import CONFIG, ms_to_tick, tick_to_ms


class ErrorType(Enum):
    MIDI = "MIDI"
    JSON = "JSON"
    PNG = "PNG"
    GRADE = "GRADE"
    STORAGE = "STORAGE"
    HARDWARE = "HARDWARE"
    SPI = "SPI"
    I2C = "I2C"


@dataclass(frozen=True)
class ValidationError:
    error_code: str
    error_type: ErrorType
    description: str
    path: Optional[Path] = None
    field: Optional[str] = None
    fatal: bool = True

    def __str__(self) -> str:
        loc = str(self.path) if self.path else "?"
        if self.field:
            return f"{loc}:{self.field} {self.description}"
        return f"{loc}:{self.description}"


# JSON 可显示的字符集：3x4 字体字符 + 空格
_DISPLAYABLE_CHARS = set(CONFIG.FONTS.FONT_3X4_CHARS) | {" "}


def validate_cover_png(path: Path) -> List[ValidationError]:
    """验证封面 PNG：存在、可解析、每个像素纯黑或纯白。"""
    errors: List[ValidationError] = []
    if not path.exists():
        errors.append(ValidationError("PNG_MISSING", ErrorType.PNG, "Cover Illustration PNG not found", path))
        return errors
    try:
        with Image.open(path) as im:
            gray = im.convert("L")
            for v in gray.getdata():
                if v not in (0, 255):
                    errors.append(ValidationError(
                        "PNG_NOT_1BIT", ErrorType.PNG, "Pixels are not purely black or white", path
                    ))
                    break
    except Exception as exc:  # noqa: BLE001
        errors.append(ValidationError("PNG_INVALID", ErrorType.PNG, f"PNG could not be parsed: {exc}", path))
    return errors


def validate_json(path: Path, midi_total_ms: float) -> List[ValidationError]:
    """验证歌曲 JSON。preview_end_ms 不能超过 MIDI 长度。"""
    errors: List[ValidationError] = []
    if not path.exists():
        errors.append(ValidationError("JSON_MISSING", ErrorType.JSON, "JSON not found", path))
        return errors
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        errors.append(ValidationError("JSON_SYNTAX", ErrorType.JSON, f"JSON has syntax errors: {exc}", path))
        return errors

    if not isinstance(data, dict):
        errors.append(ValidationError("JSON_TYPE", ErrorType.JSON, "JSON root must be an object", path))
        return errors

    for key in ("title", "artist", "chart_author"):
        if key not in data:
            errors.append(ValidationError("JSON_MISSING_FIELD", ErrorType.JSON, "Missing required field", path, key))
        elif not isinstance(data[key], str):
            errors.append(ValidationError("JSON_FIELD_TYPE", ErrorType.JSON, "Field must be a string", path, key))
        elif any(ch not in _DISPLAYABLE_CHARS for ch in data[key]):
            errors.append(ValidationError(
                "JSON_UNSUPPORTED_CHAR", ErrorType.JSON, "Has unsupported char", path, key, fatal=False
            ))

    ps = data.get("preview_start_ms")
    pe = data.get("preview_end_ms")
    if not isinstance(ps, int) or ps < 0:
        errors.append(ValidationError("JSON_PREVIEW_START", ErrorType.JSON, "preview_start_ms must be a non-negative int", path))
    elif ps > midi_total_ms + 1e-6:
        errors.append(ValidationError("JSON_PREVIEW_START_EXCEED", ErrorType.JSON, "preview_start_ms too long", path))
    # preview_end_ms 为新规则下的可选字段（预览已改为「预览点→曲终」）；
    # 仅在提供时校验，保持对旧文件的兼容。
    if pe is not None:
        if not isinstance(pe, int) or pe < 0:
            errors.append(ValidationError("JSON_PREVIEW_END", ErrorType.JSON, "preview_end_ms must be a non-negative int", path))
        elif isinstance(ps, int):
            if pe <= ps:
                errors.append(ValidationError("JSON_PREVIEW_RANGE", ErrorType.JSON, "preview_end_ms must be greater than preview_start_ms", path))
            if pe > midi_total_ms + 1e-6:
                errors.append(ValidationError("JSON_PREVIEW_EXCEED", ErrorType.JSON, "preview_end_ms too long", path))
    return errors


def validate_chart(chart_notes) -> List[ValidationError]:
    """验证谱面：长键 tail > head；同 lane 谱面 Note 不重叠。"""
    from .models import NoteType

    errors: List[ValidationError] = []
    for note in chart_notes:
        if note.type is NoteType.LONG:
            if note.tail_time is None or note.tail_time <= note.head_time:
                errors.append(ValidationError(
                    "CHART_LONG_TAIL", ErrorType.MIDI, "LongT must be greater than LongH", field=f"note_id={note.note_id}"
                ))

    by_lane = {}
    for note in chart_notes:
        by_lane.setdefault(note.lane, []).append(note)
    for lane, notes in by_lane.items():
        notes.sort(key=lambda n: (n.head_time, n.note_id))
        for prev, cur in zip(notes, notes[1:]):
            prev_end = prev.tail_time if prev.type is NoteType.LONG else prev.head_time
            overlap = cur.head_time < prev_end or (
                prev.type is NoteType.SINGLE and cur.head_time == prev.head_time
            )
            if overlap:
                errors.append(ValidationError(
                    "CHART_OVERLAP", ErrorType.MIDI,
                    f"T{lane} Overlapping Note", field=f"note_id={prev.note_id},{cur.note_id}"
                ))
    return errors


def validate_chart_pitch(chart_pitch_errors) -> List[ValidationError]:
    """验证谱面轨道音高合法：FL channel 10/11 中只允许 10/11/12/13。"""
    errors: List[ValidationError] = []
    for rn in chart_pitch_errors:
        errors.append(ValidationError(
            "CHART_PITCH", ErrorType.MIDI,
            f"Track{rn.fl_channel} has invalid pitch {rn.pitch} must be C#1, C1, B0, A#0 in FL Studio",
            field=f"track_index={rn.track_index}",
        ))
    return errors


def validate_breaks(break_notes, chart_notes_raw, tempo_map) -> List[ValidationError]:
    """验证 track9 中场休息（见 plan/前奏中场休息尾奏需求.txt）：
    - 单条休息时长 >= BREAK_MIN_MS（3s，淡入1s+淡出1s 不重叠）。
    - 同一时间只允许一条休息（不叠置）。
    - 不与 track10/11 谱面音符的 MIDI 时间重叠。
    - 只允许出现在第一个 key 之后、最后一个 key 结束之前。
    """
    from .midi_parser import RawNote

    errors: List[ValidationError] = []
    spans = sorted(break_notes, key=lambda b: (b.start_time, b.end_time))
    min_ms = CONFIG.MIDI.BREAK_MIN_MS

    for b in spans:
        if b.duration < ms_to_tick(min_ms):
            errors.append(ValidationError(
                "BREAK_TOO_SHORT", ErrorType.MIDI,
                f"Break time {tick_to_ms(b.duration):.0f}ms < {min_ms}ms",
                field=f"track_index={b.track_index}",
            ))
    for prev, cur in zip(spans, spans[1:]):
        if cur.start_time < prev.end_time:
            errors.append(ValidationError(
                "BREAK_OVERLAP", ErrorType.MIDI, "track9 has overlapping Breaks",
                field=f"track_index={cur.track_index}",
            ))

    # 谱面音符的 MIDI 时间跨度（ms）
    chart_spans = [
        (tempo_map.tick_to_ms(rn.start_tick), tempo_map.tick_to_ms(rn.end_tick))
        for rn in chart_notes_raw
        if isinstance(rn, RawNote)
    ]
    for b in spans:
        b_start = tick_to_ms(b.start_time)
        b_end = tick_to_ms(b.end_time)
        for cs, ce in chart_spans:
            if b_start < ce and cs < b_end:
                errors.append(ValidationError(
                    "BREAK_CHART_OVERLAP", ErrorType.MIDI,
                    "track9 break overlaps with chart notes. 10/11 notes not allowed when 9 is present",
                    field=f"track_index={b.track_index}",
                ))
                break

    # 位置约束：第一个 key 之后、最后一个 key 结束之前
    if chart_spans:
        first_key_ms = min(cs for cs, _ in chart_spans)
        last_key_ms = max(ce for _, ce in chart_spans)
        for b in spans:
            b_start = tick_to_ms(b.start_time)
            b_end = tick_to_ms(b.end_time)
            if b_start < first_key_ms:
                errors.append(ValidationError(
                    "BREAK_BEFORE_FIRST_KEY", ErrorType.MIDI,
                    "track9 break is not allowed before the first key",
                    field=f"track_index={b.track_index}",
                ))
            if b_end > last_key_ms:
                errors.append(ValidationError(
                    "BREAK_AFTER_LAST_KEY", ErrorType.MIDI,
                    "track9 break is not allowed after the last key",
                    field=f"track_index={b.track_index}",
                ))
    return errors


def validate_midi_file(path: Path) -> List[ValidationError]:
    """验证 MIDI 文件能否被解析。"""
    errors: List[ValidationError] = []
    if not path.exists():
        errors.append(ValidationError("MIDI_MISSING", ErrorType.MIDI, "MIDI not found", path))
        return errors
    try:
        from .midi_parser import parse_midi
        parse_midi(path)
    except Exception as exc:  # noqa: BLE001
        errors.append(ValidationError("MIDI_INVALID", ErrorType.MIDI, f"MIDI could not be parsed: {exc}", path))
    return errors


def validate_grade_json(path: Path) -> List[ValidationError]:
    """验证 grade.json。不存在视为合法空对象。"""
    errors: List[ValidationError] = []
    if not path.exists():
        return errors
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        errors.append(ValidationError("GRADE_SYNTAX", ErrorType.GRADE, f"grade.json syntax error: {exc}", path))
        return errors
    if not isinstance(data, dict):
        errors.append(ValidationError("GRADE_TYPE", ErrorType.GRADE, "grade.json root must be an object", path))
        return errors

    valid_status = {"P", "F", "C", "L"}
    valid_grade = {"S", "A", "B", "C", "D"}
    for song_id, rec in data.items():
        if not isinstance(rec, dict):
            errors.append(ValidationError("GRADE_RECORD_TYPE", ErrorType.GRADE, "record must be an object", path, song_id))
            continue
        bs = rec.get("best_score")
        if bs is not None and (not isinstance(bs, int) or not 0 <= bs <= 1000):
            errors.append(ValidationError("GRADE_SCORE_RANGE", ErrorType.GRADE, "best_score must be an integer between 0 and 1000", path, song_id))
        st = rec.get("best_status")
        if st is not None and st not in valid_status:
            errors.append(ValidationError("GRADE_STATUS_ENUM", ErrorType.GRADE, "best_status must be P/F/C/L", path, song_id))
        gr = rec.get("best_grade")
        if gr is not None and gr not in valid_grade:
            errors.append(ValidationError("GRADE_GRADE_ENUM", ErrorType.GRADE, "best_grade must be S/A/B/C/D", path, song_id))
        # P 必须 score=1000 一致性
        if st == "P" and isinstance(bs, int) and bs != 1000:
            errors.append(ValidationError("GRADE_P_INCONSISTENT", ErrorType.GRADE, "best_status=P but best_score!=1000", path, song_id))
    return errors
