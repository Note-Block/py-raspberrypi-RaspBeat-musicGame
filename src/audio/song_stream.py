"""关卡歌曲音乐流播放器：单遍播放（支持起点偏移），lookahead 下发到 FPGA。

与 LoopMusicPlayer 的区别：
- 单遍（不循环）；start() 支持 skip_tick（REPLAY 跳过前奏用）。
- 事件表以「关卡开始（game_tick=0 起）」为基准，与谱面同一时间轴；
  skip 时整体左移 skip_tick（第一个保留音符从 ~0 开始）。
- finished：游标耗尽且当前 tick 越过流末尾（尾奏衔接判定用）。
- 关卡结束后实例可原样移交（Runtime 尾奏 / PreviewMusicPlayer 接管），
  期间 game_tick 不重置，续播无缝。
- 静音模式（-S）：只推进游标、不下发，保证状态与有声模式一致。
"""
from __future__ import annotations

from typing import List, Optional

from config import CONFIG, ms_to_tick
from content.models import AudioEvent
from hardware.fpga_events import FpgaStatus
from hardware.fpga_link import FpgaLink


class SongStreamPlayer:
    def __init__(self, fpga: FpgaLink, mute: bool = False) -> None:
        self.fpga = fpga
        self.mute = mute
        self.active = False
        self.source: Optional[str] = None
        self.events: List[AudioEvent] = []   # 重锚定后的事件（相对关卡开始）
        self.cursor = 0
        self.high_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_HIGH_MS)
        self.low_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_LOW_MS)
        self.max_batch = CONFIG.TIMING.AUDIO_MAX_EVENTS_PER_FRAME
        self._total_tick = 0
        self._skip_tick = 0
        self._end_tick = 0        # 流末尾（last event target+duration，相对关卡开始）
        self._finished = False

    # ---- 生命周期 ----

    def start(self, events: List[AudioEvent], total_tick: int,
              skip_tick: int = 0, source: str = "") -> None:
        """开始新流。事件表以关卡开始为基准；skip_tick>0 时跳过前 skip_tick。

        跨界音符（start < skip < end）从 0 开始续响，保证 REPLAY 音乐不断。
        """
        self.active = True
        self.source = source
        self._total_tick = max(0, total_tick)
        self._skip_tick = max(0, skip_tick)
        self.events = self._anchor(events, self._skip_tick)
        self.cursor = 0
        self._finished = False
        last_end = max((e.target_time + e.duration for e in self.events), default=0)
        self._end_tick = max(self._total_tick - self._skip_tick, last_end)
        self.fpga.clear_audio()

    @staticmethod
    def _anchor(events: List[AudioEvent], skip_tick: int) -> List[AudioEvent]:
        out: List[AudioEvent] = []
        for e in events:
            if e.target_time + e.duration <= skip_tick:
                continue                       # 完全在 skip 之前：丢弃
            s = e.target_time - skip_tick
            if s < 0:                          # 跨界音符：截断到 0 开始
                dur = e.duration + s
                if dur <= 0:
                    continue
                out.append(AudioEvent(target_time=0, voice_id=e.voice_id,
                                      midi_note=e.midi_note, duration=dur,
                                      sequence=e.sequence))
            else:
                out.append(AudioEvent(target_time=s, voice_id=e.voice_id,
                                      midi_note=e.midi_note, duration=e.duration,
                                      sequence=e.sequence))
        out.sort(key=lambda e: (e.target_time, e.sequence))
        return out

    @property
    def finished(self) -> bool:
        return self._finished

    @property
    def end_tick(self) -> int:
        """流末尾（相对关卡开始）。"""
        return self._end_tick

    def remaining_tick(self, now_tick: int) -> int:
        return max(0, self._end_tick - now_tick)

    def stop(self) -> None:
        """立即停止（失败 / 放弃用）：清队列并复位计时器。"""
        self.active = False
        self.source = None
        self.events = []
        self.cursor = 0
        self._finished = False
        self.fpga.stop_game()
        self.fpga.clear_audio()

    def interrupt(self, current_tick: int) -> None:
        """立即停声（暂停用）：清 FPGA 队列，游标回退到未开始的事件。

        恢复后 update() 按 lookahead 重新发送；正在发声的音符不重发（暂停即静音）。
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

    def reanchor(self, tick: int) -> None:
        """以 tick 为新锚点无缝续播（暂停返回菜单接管用）。

        与 interrupt 不同：正在发声的音符（start < tick < end）以 tick 为起点
        截断续响（立即重发），后续音符按原时间继续——音乐没有断口。
        """
        if not self.active:
            return
        self.fpga.clear_audio()
        resume: List[AudioEvent] = []
        future: List[AudioEvent] = []
        for e in self.events:
            if e.target_time + e.duration <= tick:
                continue
            if e.target_time < tick:
                dur = e.duration - (tick - e.target_time)
                resume.append(AudioEvent(
                    target_time=tick, voice_id=e.voice_id, midi_note=e.midi_note,
                    duration=dur, sequence=e.sequence))
            else:
                future.append(e)
        self.events = sorted(resume + future, key=lambda e: (e.target_time, e.sequence))
        self.cursor = len(resume)           # resume 事件已在下方发出
        if resume and not self.mute:
            self.fpga.send_audio_events(resume)
        self._finished = False

    # ---- 主循环 ----

    def preload(self, status: FpgaStatus) -> None:
        """PREPARE 阶段预装 lookahead 事件，但跳过「开局即响」（target=当前 tick）
        的事件：它们由 flush_start 在 start_game 后补发，避免准备期先发声。"""
        if not self.active:
            return
        now_tick = status.game_tick
        high = now_tick + self.high_tick
        batch: List[AudioEvent] = []
        limit = 0 if self.mute else self.max_batch
        while (self.cursor < len(self.events)
               and self.events[self.cursor].target_time <= high
               and (limit == 0 or len(batch) < limit)):
            e = self.events[self.cursor]
            if e.target_time == now_tick:
                break       # 开局即响：留给 flush_start
            batch.append(e)
            self.cursor += 1
        if batch and not self.mute:
            self.fpga.send_audio_events(batch)

    def flush_start(self, status: FpgaStatus) -> None:
        """开局瞬间补发当前 lookahead 内未发送的事件（含 tick=0 的截断续响），
        与谱面同刻开始发声。"""
        if not self.active:
            return
        high = status.game_tick + self.high_tick
        batch: List[AudioEvent] = []
        limit = 0 if self.mute else self.max_batch
        while (self.cursor < len(self.events)
               and self.events[self.cursor].target_time <= high
               and (limit == 0 or len(batch) < limit)):
            batch.append(self.events[self.cursor])
            self.cursor += 1
        if batch and not self.mute:
            self.fpga.send_audio_events(batch)

    def update(self, now_tick: int, status: FpgaStatus) -> None:
        """低水位触发补充，发送到高水位。静音模式只推进游标、不下发。"""
        if not self.active:
            return
        if not self._finished and self.cursor >= len(self.events) \
                and now_tick >= self._end_tick:
            self._finished = True
        if status.audio_horizon < now_tick + self.low_tick:
            high = now_tick + self.high_tick
            batch: List[AudioEvent] = []
            limit = 0 if self.mute else self.max_batch
            while (self.cursor < len(self.events)
                   and self.events[self.cursor].target_time <= high
                   and (limit == 0 or len(batch) < limit)):
                batch.append(self.events[self.cursor])
                self.cursor += 1
            if batch and not self.mute:
                self.fpga.send_audio_events(batch)
