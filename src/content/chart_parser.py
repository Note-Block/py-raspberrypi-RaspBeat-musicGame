"""谱面解析：把谱面原始音符转换为 ChartNote（单键/长键）。

规则（docs/SPEC_CHANGES.md SC-4）：
- FL channel 10 -> 单键（只取 note_on）。
- FL channel 11 -> 长键（note_on + note_off）。
- 谱面音高 -> lane：10->T4, 11->T3, 12->T2, 13->T1。
"""
from __future__ import annotations

from typing import List

from config import CONFIG, ms_to_tick
from .midi_parser import RawNote
from .models import ChartNote, NoteType, TempoMap


def parse_chart(raw_notes: List[RawNote], tempo_map: TempoMap) -> List[ChartNote]:
    """把谱面原始音符解析为 ChartNote 列表（按 head_time 升序）。

    单键/长键按 FL channel 区分（10=单键，11=长键）；非法音高由 validator 报告并在此跳过。
    """
    if not raw_notes:
        return []

    pitch_to_lane = CONFIG.MIDI.PITCH_TO_LANE
    long_ch = CONFIG.MIDI.CHART_LONG_CHANNEL

    notes: List[ChartNote] = []
    note_id = 0
    for rn in raw_notes:
        lane = pitch_to_lane.get(rn.pitch)
        if lane is None:
            continue  # 非法音高，validator 已报告，此处跳过
        head_time = ms_to_tick(tempo_map.tick_to_ms(rn.start_tick))
        if rn.fl_channel == long_ch:
            tail_time = ms_to_tick(tempo_map.tick_to_ms(rn.end_tick))
            notes.append(ChartNote(
                note_id=note_id, lane=lane, type=NoteType.LONG,
                head_time=head_time, tail_time=tail_time,
            ))
        else:
            notes.append(ChartNote(
                note_id=note_id, lane=lane, type=NoteType.SINGLE, head_time=head_time,
            ))
        note_id += 1

    notes.sort(key=lambda n: (n.head_time, n.note_id))
    return notes
