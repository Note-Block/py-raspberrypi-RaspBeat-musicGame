"""MIDI 文件解析：Tempo Map + 音乐音符 + 谱面原始音符。

解析规则见 docs/SPEC_CHANGES.md SC-4：
- 通过 track name 末尾数字解析 FL channel ID。
- FL channel 1~5 = 音乐轨道（音符统一上移 OCTAVE_SHIFT 补偿）。
- FL channel 10 = 单键谱面；11 = 长键谱面。
- 其他 track 忽略。

parse_midi_full()：完整试听用，所有轨道都视为音乐（无轨道分类检测）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import mido

from config import CONFIG, ms_to_tick
from .models import BreakSpan, MusicNote, TempoMap


def parse_fl_channel(track_name: str) -> int:
    """从 track name 解析 FL channel ID（最后一个空格右边的数字）。

    "3x Osc 1" -> 1；"FL Keys 10" -> 10；""（conductor 轨）-> -1（无法解析）。
    """
    parts = track_name.rstrip().split()
    if not parts:
        return -1
    last = parts[-1]
    return int(last) if last.isdigit() else -1


@dataclass(frozen=True)
class RawNote:
    """解析出的原始音符（未分类）。tick 均为 MIDI tick。"""
    channel: int
    pitch: int
    start_tick: int
    end_tick: int
    track_index: int
    source_index: int
    fl_channel: int = -1   # 从 track name 解析出的 FL channel ID；-1 表示无法解析


@dataclass
class MidiParseResult:
    tempo_map: TempoMap
    music_notes: List[MusicNote] = field(default_factory=list)
    chart_notes_raw: List[RawNote] = field(default_factory=list)
    chart_pitch_errors: List[RawNote] = field(default_factory=list)
    break_notes: List[BreakSpan] = field(default_factory=list)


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
        fl_channel = parse_fl_channel(track.name)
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
                        fl_channel=fl_channel,
                    ))
                    source_index += 1
                    total_ticks = max(total_ticks, abs_tick)
        total_ticks = max(total_ticks, abs_tick)
    return notes, total_ticks


def parse_midi(path: Path, octave_shift: Optional[int] = None) -> MidiParseResult:
    """解析 MIDI 文件，返回 TempoMap + 音乐音符 + 谱面原始音符。

    octave_shift 为 None 时使用 CONFIG.MIDI.OCTAVE_SHIFT（FL 导出的标准补偿）。
    """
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
    music_channels = CONFIG.MIDI.MUSIC_CHANNELS
    single_ch = CONFIG.MIDI.CHART_SINGLE_CHANNEL
    long_ch = CONFIG.MIDI.CHART_LONG_CHANNEL
    break_ch = CONFIG.MIDI.BREAK_CHANNEL
    shift = CONFIG.MIDI.OCTAVE_SHIFT if octave_shift is None else octave_shift
    for rn in raw_notes:
        if rn.fl_channel in music_channels:
            result.music_notes.append(MusicNote(
                start_time=ms_to_tick(tempo_map.tick_to_ms(rn.start_tick)),
                end_time=ms_to_tick(tempo_map.tick_to_ms(rn.end_tick)),
                midi_note=max(0, min(rn.pitch + shift, 127)),  # FL 导出低 8 度，上移补偿
                track_index=rn.track_index,
                channel=rn.channel,
                source_index=rn.source_index,
                start_tick=rn.start_tick,
                end_tick=rn.end_tick,
            ))
        elif rn.fl_channel in (single_ch, long_ch):
            if rn.pitch in chart_pitches:
                result.chart_notes_raw.append(rn)
            else:
                result.chart_pitch_errors.append(rn)
        elif rn.fl_channel == break_ch:
            # track9：休息控制轨。音高无限制；note_on/note_off 即休息起止。
            result.break_notes.append(BreakSpan(
                start_time=ms_to_tick(tempo_map.tick_to_ms(rn.start_tick)),
                end_time=ms_to_tick(tempo_map.tick_to_ms(rn.end_tick)),
                track_index=rn.track_index,
                source_index=rn.source_index,
                start_tick=rn.start_tick,
                end_tick=rn.end_tick,
            ))
        # 其他 fl_channel（含 -1）一律忽略
    return result


def parse_midi_full(path: Path, octave_shift: Optional[int] = None) -> Tuple[TempoMap, List[MusicNote]]:
    """解析完整 MIDI：所有轨道的音符都视为音乐（不分 FL channel，不做谱面/休息
    检测），音高默认保留 OCTAVE_SHIFT（+12）补偿。供整曲试听（test_play_midi）用。

    octave_shift 为 None 时使用 CONFIG.MIDI.OCTAVE_SHIFT；传 0 表示不做任何补偿。
    """
    midi = mido.MidiFile(str(path))
    tempo_events = _iter_tempo_events(midi)
    raw_notes, total_ticks = _iter_raw_notes(midi)
    tempo_map = TempoMap(
        ticks_per_beat=midi.ticks_per_beat,
        tempo_events=tempo_events or [(0, CONFIG.MIDI.DEFAULT_TEMPO_US)],
        total_ticks=total_ticks,
    )
    shift = CONFIG.MIDI.OCTAVE_SHIFT if octave_shift is None else octave_shift
    notes: List[MusicNote] = []
    for rn in raw_notes:
        notes.append(MusicNote(
            start_time=ms_to_tick(tempo_map.tick_to_ms(rn.start_tick)),
            end_time=ms_to_tick(tempo_map.tick_to_ms(rn.end_tick)),
            midi_note=max(0, min(rn.pitch + shift, 127)),
            track_index=rn.track_index,
            channel=rn.channel,
            source_index=rn.source_index,
            start_tick=rn.start_tick,
            end_tick=rn.end_tick,
        ))
    return tempo_map, notes
