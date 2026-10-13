"""Voice 分配器（纯逻辑，不依赖 SPI）。

规则：
- 最多 8 个 Voice（Voice1 优先，编号最小空闲优先）。
- 任意时刻同时发声数 <= 8；超出的 Note 按 MIDI note number 从高到低丢弃。
- 同音高用 (track_index, channel, source_index) 稳定 tie-break。
- 同时刻：先释放 end_time 已到的 Voice，再分配新 Note（先 Note-Off 再 Note-On）。
- 被丢弃的 Note 永不补发。
"""
from __future__ import annotations

from typing import List, Optional

from config import CONFIG
from content.models import AudioEvent, MusicNote
from .music_events import sort_notes

NUM_VOICES = 8


def allocate_voices(music_notes: List[MusicNote]) -> List[AudioEvent]:
    notes = sort_notes(list(music_notes))
    if not notes:
        return []

    voice_end: List[Optional[int]] = [None] * NUM_VOICES
    audio_events: List[AudioEvent] = []
    seq = 0
    i = 0
    n = len(notes)

    while i < n:
        t = notes[i].start_time

        # 1) 释放 end_time <= t 的 Voice（先 Note-Off）
        for v in range(NUM_VOICES):
            if voice_end[v] is not None and voice_end[v] <= t:
                voice_end[v] = None

        # 2) 收集 t 时刻开始的一批 Note（保持 source 稳定顺序）
        j = i
        batch: List[MusicNote] = []
        while j < n and notes[j].start_time == t:
            batch.append(notes[j])
            j += 1
        i = j

        free = [v for v in range(NUM_VOICES) if voice_end[v] is None]

        kept = batch
        if len(batch) > len(free):
            # 按音高从高到低丢弃，保留音高最低的 len(free) 个
            ordered = sorted(
                enumerate(batch),
                key=lambda pair: (-pair[1].midi_note, pair[1].track_index, pair[1].channel, pair[1].source_index),
            )
            drop_count = len(batch) - len(free)
            drop_indices = {idx for idx, _ in ordered[:drop_count]}
            kept = [nt for idx, nt in enumerate(batch) if idx not in drop_indices]

        # 3) 按稳定顺序分配 Voice1->Voice8 最低编号空闲
        kept = sorted(kept, key=lambda nt: (nt.track_index, nt.channel, nt.source_index))
        for k, note in enumerate(kept):
            v = free[k]
            voice_end[v] = note.end_time
            audio_events.append(AudioEvent(
                target_time=note.start_time,
                voice_id=v,
                midi_note=note.midi_note,
                duration=max(note.end_time - note.start_time, 0),
                sequence=seq,
            ))
            seq += 1

    return audio_events
