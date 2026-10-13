"""音乐事件工具：MusicNote 稳定排序 + 预览区间裁剪。"""
from __future__ import annotations

from typing import List

from config import ms_to_tick
from content.models import MusicNote


def sort_notes(notes: List[MusicNote]) -> List[MusicNote]:
    """按 (start_time, source_index) 稳定排序。source_index 唯一保证确定性。"""
    return sorted(notes, key=lambda n: (n.start_time, n.source_index))


def clip_for_preview(notes: List[MusicNote], preview_start_ms: int, preview_end_ms: int) -> List[MusicNote]:
    """把音符裁剪到 [preview_start_ms, preview_end_ms]，跨边界音符截断。"""
    start_tick = ms_to_tick(preview_start_ms)
    end_tick = ms_to_tick(preview_end_ms)
    clipped: List[MusicNote] = []
    for n in notes:
        if n.end_time <= start_tick or n.start_time >= end_tick:
            continue
        s = max(n.start_time, start_tick)
        e = min(n.end_time, end_tick)
        if e <= s:
            continue
        clipped.append(MusicNote(
            start_time=s,
            end_time=e,
            midi_note=n.midi_note,
            track_index=n.track_index,
            channel=n.channel,
            source_index=n.source_index,
            start_tick=n.start_tick,
            end_tick=n.end_tick,
        ))
    return sort_notes(clipped)
