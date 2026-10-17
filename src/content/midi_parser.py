"""MIDI 文件解析：Tempo Map + 音乐音符 + 谱面原始音符。

解析规则见 docs/SPEC_CHANGES.md SC-1：
- 谱面音符 = MIDI note 10/11/12/13（其余音高一律为音乐音符）。
- 单键/长键的区分由 chart_parser.py 按通道中位时长决定。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Tuple

import mido

from config import CONFIG, ms_to_tick
from .models import MusicNote, TempoMap


@dataclass(frozen=True)
class RawNote:
    """解析出的原始音符（未分类）。tick 均为 MIDI tick。"""
    channel: int
    pitch: int
    start_tick: int
    end_tick: int
    track_index: int
    source_index: int


@dataclass
class MidiParseResult:
    tempo_map: TempoMap
    music_notes: List[MusicNote] = field(default_factory=list)
    chart_notes_raw: List[RawNote] = field(default_factory=list)


def _iter_tempo_events(midi: mido.MidiFile) -> List[Tuple[int, int]]:
    """收集所有轨道的 set_tempo 事件（绝对 MIDI tick, tempo_us_per_beat）。"""
    events: List[Tuple[int, int]] = []
    for track in midi.tracks:
        abs_tick = 0
        for msg in track:
            abs_tick += msg.time
            if msg.type == "set_tempo":
                events.append((abs_tick, msg.tempo))
    return events


def _iter_raw_notes(midi: mido.MidiFile) -> Tuple[List[RawNote], int]:
    """收集所有轨道的音符，返回 (raw_notes, total_ticks)。"""
    notes: List[RawNote] = []
    total_ticks = 0
    source_index = 0
    for track_index, track in enumerate(midi.tracks):
        abs_tick = 0
        open_notes: dict[Tuple[int, int], List[int]] = {}  # (channel, pitch) -> [start ticks]
        for msg in track:
            abs_tick += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                open_notes.setdefault((msg.channel, msg.note), []).append(abs_tick)
            elif msg.type in ("note_off", "note_on") and (
                msg.type == "note_off" or msg.velocity == 0
            ):
                key = (msg.channel, msg.note)
                if key in open_notes and open_notes[key]:
                    start = open_notes[key].pop(0)
                    notes.append(RawNote(
                        channel=msg.channel,
                        pitch=msg.note,
                        start_tick=start,
                        end_tick=abs_tick,
                        track_index=track_index,
                        source_index=source_index,
                    ))
                    source_index += 1
                    total_ticks = max(total_ticks, abs_tick)
        total_ticks = max(total_ticks, abs_tick)
    return notes, total_ticks


def parse_midi(path: Path) -> MidiParseResult:
    """解析 MIDI 文件，返回 TempoMap + 音乐音符 + 谱面原始音符。"""
    midi = mido.MidiFile(str(path))
    tempo_events = _iter_tempo_events(midi)
    raw_notes, total_ticks = _iter_raw_notes(midi)

    tempo_map = TempoMap(
        ticks_per_beat=midi.ticks_per_beat,
        tempo_events=tempo_events or [(0, CONFIG.MIDI.DEFAULT_TEMPO_US)],
        total_ticks=total_ticks,
    )

    result = MidiParseResult(tempo_map=tempo_map)
    chart_pitches = CONFIG.MIDI.CHART_NOTE_PITCHES
    shift = CONFIG.MIDI.OCTAVE_SHIFT
    for rn in raw_notes:
        if rn.pitch in chart_pitches:
            result.chart_notes_raw.append(rn)
        else:
            result.music_notes.append(MusicNote(
                start_time=ms_to_tick(tempo_map.tick_to_ms(rn.start_tick)),
                end_time=ms_to_tick(tempo_map.tick_to_ms(rn.end_tick)),
                midi_note=min(rn.pitch + shift, 127),  # FL 导出低 8 度，上移补偿
                track_index=rn.track_index,
                channel=rn.channel,
                source_index=rn.source_index,
                start_tick=rn.start_tick,
                end_tick=rn.end_tick,
            ))
    return result
