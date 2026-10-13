"""预览播放：把 SongMeta preview 区间应用到音乐事件，循环播放。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from config import ms_to_tick
from content.models import AudioEvent, MusicNote, SongPackage
from .music_events import clip_for_preview
from .voice_allocator import allocate_voices


@dataclass(frozen=True)
class PreviewClip:
    """一个循环的预览音频事件（相对时间，起点=0）。"""
    events: tuple
    loop_duration_tick: int


def build_preview(package: SongPackage) -> PreviewClip:
    """裁剪 + 分配 Voice，输出相对 loop 起点的 AudioEvent。"""
    start_ms = package.meta.preview_start_ms
    end_ms = package.meta.preview_end_ms
    start_tick = ms_to_tick(start_ms)
    end_tick = ms_to_tick(end_ms)

    clipped = clip_for_preview(list(package.music_notes), start_ms, end_ms)
    rebased = [
        MusicNote(
            start_time=max(n.start_time - start_tick, 0),
            end_time=min(n.end_time - start_tick, end_tick - start_tick),
            midi_note=n.midi_note,
            track_index=n.track_index,
            channel=n.channel,
            source_index=n.source_index,
        )
        for n in clipped
    ]
    events = allocate_voices(rebased)
    return PreviewClip(events=tuple(events), loop_duration_tick=end_tick - start_tick)


class PreviewPlayer:
    """持有当前预览 Clip，维护循环。"""

    def __init__(self) -> None:
        self._clip: Optional[PreviewClip] = None
        self._song_id: Optional[str] = None

    @property
    def active(self) -> bool:
        return self._clip is not None

    @property
    def song_id(self) -> Optional[str]:
        return self._song_id

    def start(self, package: SongPackage) -> PreviewClip:
        self._song_id = package.song_id
        self._clip = build_preview(package)
        return self._clip

    def stop(self) -> None:
        self._clip = None
        self._song_id = None

    def events_for_loop(self, loop_index: int) -> List[AudioEvent]:
        """返回第 loop_index 个循环的绝对时间 AudioEvent。"""
        if self._clip is None:
            return []
        offset = loop_index * self._clip.loop_duration_tick
        out = []
        for i, e in enumerate(self._clip.events):
            out.append(AudioEvent(
                target_time=e.target_time + offset,
                voice_id=e.voice_id,
                midi_note=e.midi_note,
                duration=e.duration,
                sequence=i,
            ))
        return out
