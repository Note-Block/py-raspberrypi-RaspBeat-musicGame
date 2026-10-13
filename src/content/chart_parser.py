"""谱面解析：把谱面原始音符转换为 ChartNote（单键/长键）。

规则（docs/SPEC_CHANGES.md SC-1）：
- 谱面音高 -> lane：10->T4, 11->T3, 12->T2, 13->T1。
- 单键/长键：按通道中位时长区分。median < CHART_LONG_MIN_MS -> 单键通道，否则长键通道。
"""
from __future__ import annotations

from statistics import median
from typing import Dict, List

from config import CONFIG, ms_to_tick
from .midi_parser import RawNote
from .models import ChartNote, NoteType, TempoMap


def _channel_is_long(raw_notes: List[RawNote], tempo_map: TempoMap) -> Dict[int, bool]:
    by_channel: Dict[int, List[RawNote]] = {}
    for rn in raw_notes:
        by_channel.setdefault(rn.channel, []).append(rn)

    result: Dict[int, bool] = {}
    for channel, notes in by_channel.items():
        durations_ms = [
            tempo_map.tick_to_ms(n.end_tick) - tempo_map.tick_to_ms(n.start_tick)
            for n in notes
        ]
        result[channel] = median(durations_ms) >= CONFIG.MIDI.CHART_LONG_MIN_MS
    return result


def parse_chart(raw_notes: List[RawNote], tempo_map: TempoMap) -> List[ChartNote]:
    """把谱面原始音符解析为 ChartNote 列表（按 head_time 升序）。"""
    if not raw_notes:
        return []

    is_long = _channel_is_long(raw_notes, tempo_map)
    pitch_to_lane = CONFIG.MIDI.PITCH_TO_LANE

    notes: List[ChartNote] = []
    for i, rn in enumerate(raw_notes):
        lane = pitch_to_lane[rn.pitch]
        head_time = ms_to_tick(tempo_map.tick_to_ms(rn.start_tick))
        if is_long[rn.channel]:
            tail_time = ms_to_tick(tempo_map.tick_to_ms(rn.end_tick))
            notes.append(ChartNote(
                note_id=i, lane=lane, type=NoteType.LONG,
                head_time=head_time, tail_time=tail_time,
            ))
        else:
            notes.append(ChartNote(
                note_id=i, lane=lane, type=NoteType.SINGLE, head_time=head_time,
            ))

    notes.sort(key=lambda n: (n.head_time, n.note_id))
    return notes
