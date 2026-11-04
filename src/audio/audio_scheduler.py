"""音频调度：维护未来 AudioEvent 游标，按 lookahead 滚动发送到 FPGA。

- 高水位 3000ms、低水位 1500ms。
- 当 FPGA 音频队列 horizon 低于低水位时，补充到高水位。
- 绝不“到点才发命令”，全部是带目标时间的事件。
"""
from __future__ import annotations

from typing import List

from config import CONFIG, ms_to_tick
from content.models import AudioEvent
from hardware.fpga_events import FpgaStatus
from hardware.fpga_link import FpgaLink


class AudioScheduler:
    def __init__(self, fpga_link: FpgaLink, events: List[AudioEvent], mute: bool = False) -> None:
        self.fpga = fpga_link
        self.mute = mute
        self.events = sorted(events, key=lambda e: (e.target_time, e.sequence))
        self.cursor = 0
        self.high_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_HIGH_MS)
        self.low_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_LOW_MS)

    def reset(self) -> None:
        self.cursor = 0
        self.fpga.clear_audio()

    def interrupt(self, current_tick: int) -> None:
        """立即停声（暂停用）：清空 FPGA 音频队列并停全部 Voice。

        游标回退到第一个 target_time > current_tick 的事件——这些事件尚未开始，
        恢复后 update() 会按 lookahead 重新发送。正在发声的音符不重发（暂停即静音）。
        """
        self.fpga.clear_audio()
        lo, hi = 0, len(self.events)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.events[mid].target_time <= current_tick:
                lo = mid + 1
            else:
                hi = mid
        self.cursor = lo

    def update(self, current_tick: int, status: FpgaStatus) -> None:
        """低水位触发补充，发送到高水位。静音模式只推进游标、不发送。"""
        if status.audio_horizon < current_tick + self.low_tick:
            high = current_tick + self.high_tick
            batch: List[AudioEvent] = []
            while self.cursor < len(self.events) and self.events[self.cursor].target_time <= high:
                batch.append(self.events[self.cursor])
                self.cursor += 1
            if batch and not self.mute:
                self.fpga.send_audio_events(batch)
