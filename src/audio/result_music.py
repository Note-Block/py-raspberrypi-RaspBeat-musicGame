"""结算界面 BGM：循环播放 complete.mid（P/F/C）或 fail.mid（L）。

复用 AudioScheduler 的滚动 lookahead 模式：单循环事件按总时长偏移无限复制。
游戏结束后 game_tick 冻结，本模块重新 start_game 让 game_tick 从 0 走起。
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


class ResultMusicPlayer:
    """按 Status 选择 complete/fail 音乐并循环播放。"""

    def __init__(self, fpga_link: FpgaLink) -> None:
        self.fpga = fpga_link
        self.loop_events: List[AudioEvent] = []
        self.loop_tick = 0
        self.events: List[AudioEvent] = []   # 扁平绝对时间事件（按序增长）
        self.cursor = 0
        self.high_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_HIGH_MS)
        self.low_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_LOW_MS)
        self.active = False

    def start_for_status(self, status: Status) -> bool:
        """按通关状态加载对应循环音乐并启动。返回是否成功加载。"""
        name = "fail" if status is Status.L else "complete"
        midi_path: Path = CONFIG.PATHS.RES_DIR / "score" / f"{name}.mid"
        return self.start(midi_path)

    def start(self, midi_path: Path) -> bool:
        self.stop()
        if not midi_path.exists():
            return False
        parsed = parse_midi(midi_path)
        events = allocate_voices(list(parsed.music_notes))
        if not events:
            return False
        self.loop_events = sorted(events, key=lambda e: (e.target_time, e.sequence))
        self.loop_tick = ms_to_tick(parsed.tempo_map.total_ms)
        self.events = []
        self.cursor = 0
        self.fpga.clear_audio()
        self.fpga.start_game()   # game_tick 从 0 重新走，作为循环时间基准
        self.active = True
        return True

    def stop(self) -> None:
        self.active = False
        self.fpga.stop_game()
        self.fpga.clear_audio()

    # ---- 主循环调用 ----

    def update(self, now_tick: int, status: FpgaStatus) -> None:
        """按滚动 lookahead 补充事件（低水位触发）。"""
        if not self.active:
            return
        if status.audio_horizon < now_tick + self.low_tick:
            high = now_tick + self.high_tick
            self._ensure_events(high)
            batch = []
            while self.cursor < len(self.events) and self.events[self.cursor].target_time <= high:
                batch.append(self.events[self.cursor])
                self.cursor += 1
            if batch:
                self.fpga.send_audio_events(batch)

    def _ensure_events(self, upto: int) -> None:
        n = len(self.loop_events)
        if n == 0:
            return
        while True:
            k = len(self.events) // n
            base = k * self.loop_tick
            if self.loop_events[0].target_time + base > upto:
                break
            for e in self.loop_events:
                self.events.append(AudioEvent(
                    target_time=e.target_time + base,
                    voice_id=e.voice_id,
                    midi_note=e.midi_note,
                    duration=e.duration,
                    sequence=e.sequence,
                ))
