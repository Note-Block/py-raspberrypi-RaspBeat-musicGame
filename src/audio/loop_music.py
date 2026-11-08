"""整曲循环音乐播放器（title / RANDOM 菜单音乐 / 结算 BGM 共用）。

用 FPGA 的 game_tick 作为循环时间基准：启动时 start_game 让 game_tick 从 0 走，
事件按 lookahead 滚动下发，循环时把整份事件表按曲长平移。
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from config import CONFIG, ms_to_tick
from content.midi_parser import parse_midi
from content.models import AudioEvent, Status
from audio.voice_allocator import allocate_voices
from hardware.fpga_events import FpgaStatus
from hardware.fpga_link import FpgaLink


def load_midi_events(midi_path: Path) -> tuple:
    """解析 MIDI 并做 Voice 分配，返回 (events, loop_tick)。失败返回 ([], 0)。"""
    if not midi_path.exists():
        return [], 0
    parsed = parse_midi(midi_path)
    events = allocate_voices(list(parsed.music_notes))
    events.sort(key=lambda e: (e.target_time, e.sequence))
    return events, ms_to_tick(parsed.tempo_map.total_ms)


class LoopMusicPlayer:
    """把一份 AudioEvent 表按曲长无限循环播放。"""

    def __init__(self, fpga_link: FpgaLink, mute: bool = False) -> None:
        self.fpga = fpga_link
        self.mute = mute
        self.active = False
        self.source: Optional[str] = None
        self._loop_events: List[AudioEvent] = []
        self._loop_tick = 0
        self.events: List[AudioEvent] = []
        self.cursor = 0
        self.high_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_HIGH_MS)
        self.low_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_LOW_MS)

    @property
    def loop_tick(self) -> int:
        return self._loop_tick

    # ---- 控制 ----

    def start_events(self, events: List[AudioEvent], loop_tick: int,
                     source: str = "") -> bool:
        self.stop()
        if not events or loop_tick <= 0:
            return False
        self._loop_events = list(events)
        self._loop_tick = loop_tick
        self.source = source
        self.events = []
        self.cursor = 0
        self.fpga.clear_audio()
        self.fpga.start_game()      # game_tick 从 0 起，作为循环时间基准
        self.active = True
        return True

    def start_midi(self, midi_path: Path) -> bool:
        events, loop_tick = load_midi_events(midi_path)
        return self.start_events(events, loop_tick, source=str(midi_path))

    def start_for_status(self, status: Status) -> bool:
        """结算 BGM：P/F/C -> complete.mid，L -> fail.mid（整曲循环）。"""
        name = "fail" if status is Status.L else "complete"
        return self.start_midi(CONFIG.PATHS.RES_DIR / "score" / f"{name}.mid")

    def stop(self) -> None:
        if not self.active:
            # 未激活：只清理本地状态，绝不能动 FPGA（stop_game 会复位计时器、
            # clear_audio 会清掉正在播的尾奏——例如结算返回菜单时的误杀）
            self.source = None
            self._loop_events = []
            self._loop_tick = 0
            self.events = []
            self.cursor = 0
            return
        self.active = False
        self.source = None
        self._loop_events = []
        self._loop_tick = 0
        self.events = []
        self.cursor = 0
        self.fpga.stop_game()
        self.fpga.clear_audio()

    # ---- 主循环调用 ----

    def update(self, status: FpgaStatus) -> None:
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
