"""预览音乐：把歌曲 preview 区间（或 RANDOM 的 checkRandom.mid）循环播放到 FPGA。

与 ResultMusicPlayer 同思路：用 game_tick 作为循环时间基准，按 lookahead 滚动发送。
选曲切换时：立即停声 -> 等 PREVIEW_DELAY_MS -> 再启动新预览（每次切换都重新计时）。
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from config import CONFIG, ms_to_tick
from content.midi_parser import parse_midi
from content.models import AudioEvent, SongPackage
from hardware.fpga_events import FpgaStatus
from hardware.fpga_link import FpgaLink
from .preview_player import build_preview
from .voice_allocator import allocate_voices


class PreviewMusicPlayer:
    """单首预览的循环播放器（同一时刻只有一个预览）。"""

    def __init__(self, fpga_link: FpgaLink, mute: bool = False) -> None:
        self.fpga = fpga_link
        self.mute = mute
        self.song_id: Optional[str] = None
        self.active = False
        self._pending_id: Optional[str] = None
        self._pending_events: Optional[List[AudioEvent]] = None
        self._pending_loop_tick = 0
        self._pending_due_ms = 0
        self._loop_events: List[AudioEvent] = []
        self._loop_tick = 0
        self.events: List[AudioEvent] = []
        self.cursor = 0
        self.high_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_HIGH_MS)
        self.low_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_LOW_MS)

    # ---- 请求 ----

    def request_song(self, package: SongPackage, now_ms: int) -> None:
        """请求播放某首歌的 preview 区间（延迟 PREVIEW_DELAY_MS 后启动）。"""
        events, loop_tick = self._build_song_preview(package)
        self._schedule(package.song_id, events, loop_tick, now_ms)

    def request_random(self, now_ms: int) -> None:
        """RANDOM 项：循环播放 res/menu/checkRandom.mid。"""
        path: Path = CONFIG.PATHS.MENU_CHECK_RANDOM
        if not path.exists():
            self.stop()
            return
        parsed = parse_midi(path)
        events = allocate_voices(list(parsed.music_notes))
        loop_tick = ms_to_tick(parsed.tempo_map.total_ms)
        self._schedule("RANDOM", sorted(events, key=lambda e: (e.target_time, e.sequence)),
                       loop_tick, now_ms)

    def stop(self) -> None:
        """立即停止（含取消尚未到期的待启动请求）。"""
        self.active = False
        self.song_id = None
        self._pending_id = None
        self._pending_events = None
        self._loop_events = []
        self.events = []
        self.cursor = 0
        self.fpga.stop_game()
        self.fpga.clear_audio()

    # ---- 主循环调用 ----

    def update(self, now_ms: int, status: FpgaStatus) -> None:
        if self._pending_events is not None and now_ms >= self._pending_due_ms:
            self._activate()
        if not self.active:
            return
        now_tick = status.game_tick
        if status.audio_horizon < now_tick + self.low_tick:
            high = now_tick + self.high_tick
            self._ensure_events(high)
            batch = []
            while self.cursor < len(self.events) and self.events[self.cursor].target_time <= high:
                batch.append(self.events[self.cursor])
                self.cursor += 1
            if batch and not self.mute:
                self.fpga.send_audio_events(batch)

    # ---- 内部 ----

    def _build_song_preview(self, package: SongPackage):
        clip = build_preview(package)
        events = sorted(clip.events, key=lambda e: (e.target_time, e.sequence))
        return events, clip.loop_duration_tick

    def _schedule(self, song_id: str, events: List[AudioEvent], loop_tick: int, now_ms: int) -> None:
        """停掉当前预览，登记延迟启动（每次切换都重新计时）。"""
        self.stop()
        if not events or loop_tick <= 0:
            return
        self._pending_id = song_id
        self._pending_events = events
        self._pending_loop_tick = loop_tick
        self._pending_due_ms = now_ms + CONFIG.TIMING.PREVIEW_DELAY_MS

    def _activate(self) -> None:
        self._loop_events = self._pending_events or []
        self._loop_tick = self._pending_loop_tick
        self.song_id = self._pending_id
        self._pending_id = None
        self._pending_events = None
        self.events = []
        self.cursor = 0
        self.fpga.clear_audio()
        self.fpga.start_game()   # game_tick 从 0 起，作为循环时间基准
        self.active = True

    def _ensure_events(self, upto: int) -> None:
        n = len(self._loop_events)
        if n == 0:
            return
        while True:
            k = len(self.events) // n
            base = k * self._loop_tick
            if self._loop_events[0].target_time + base > upto:
                break
            for e in self._loop_events:
                self.events.append(AudioEvent(
                    target_time=e.target_time + base,
                    voice_id=e.voice_id,
                    midi_note=e.midi_note,
                    duration=e.duration,
                    sequence=e.sequence,
                ))
