"""模拟音频：8 声部方波合成（pygame.mixer）。

与 FPGA 的行为对齐：
- send_audio_events() 只入队，不立即发声；
- 到达 target_time（game tick）才起振，到 target_time + duration 停止；
- 同一 voice 上后一个事件直接覆盖前一个（对应硬件的“先停后启”）；
- clear_audio()（暂停/停止）立即静音并清空队列。

实现要点（延迟与音准）：
- 每个 MIDI 音高只合成一次并缓存；合成长度为整数个周期，
  因此可以用 loops=-1 无缝循环，长音符也不会因为缓冲结束而断音。
- 采样率与声道数以 mixer **实际**打开的参数为准（见 get_init()）：
  ALSA/WASAPI 常把「22050 单声道」强制改成「22050 立体声」，
  若仍按单声道写缓冲，SDL 会把 N 个样本当成 N/2 个立体声帧播放，
  时长减半 → 音高整整高一个八度。因此样本必须按实际声道数交织写入。
- mixer 缓冲取 CONFIG.SIM.AUDIO_BUFFER（默认 256 帧 @22050Hz ≈ 11.6ms），
  这是整条音频链路的量化延迟；AUDIO_COMP_MS 用于把它补偿掉。
"""
from __future__ import annotations

import array
from typing import Dict, List, Tuple

from config import CONFIG, ms_to_tick


class SquareWaveSynth:
    """8 声部方波合成器。未安装 pygame 时自动降级为静音（enabled=False）。"""

    def __init__(self) -> None:
        self.enabled = False
        self._rate = int(CONFIG.SIM.AUDIO_SAMPLE_RATE)
        self._out_channels = 1               # mixer 实际的声道数（设备可能强制立体声）
        self._channels: List[object] = []    # pygame.mixer.Channel 列表
        self._cache: Dict[int, object] = {}
        # (target_tick, end_tick, voice_id, midi_note)，按 target_tick 升序
        self._pending: List[Tuple[int, int, int, int]] = []
        self._active: Dict[int, int] = {}     # voice_id -> end_tick
        self._comp = self._resolve_comp()

    @property
    def device_info(self) -> Tuple[int, int]:
        """实际生效的 (采样率, 声道数)。"""
        return self._rate, self._out_channels

    def _resolve_comp(self) -> int:
        """AUDIO_COMP_MS < 0 表示自动取一个 buffer 的时长作为补偿。"""
        ms = CONFIG.SIM.AUDIO_COMP_MS
        if ms is None or ms < 0:
            ms = CONFIG.SIM.AUDIO_BUFFER * 1000.0 / max(1, self._rate)
        return ms_to_tick(ms)

    # ---- 生命周期 ----

    def init(self) -> None:
        if not CONFIG.SIM.AUDIO_ENABLED:
            return
        try:
            import pygame

            pygame.mixer.pre_init(
                self._rate, -16, 1, int(CONFIG.SIM.AUDIO_BUFFER))
            pygame.mixer.init()
            # 设备可能不认我们请求的格式：以实际打开的采样率/声道数为准
            got = pygame.mixer.get_init()
            if got:
                if got[0]:
                    self._rate = int(got[0])
                self._out_channels = max(1, int(got[2]))
                if int(got[1]) not in (-16, 16):
                    raise RuntimeError(f"unsupported mixer format {got[1]}")
            count = max(8, int(CONFIG.SIM.AUDIO_CHANNELS))
            pygame.mixer.set_num_channels(count)
            self._channels = [pygame.mixer.Channel(i) for i in range(count)]
            self._comp = self._resolve_comp()      # 用实际采样率重算补偿
            self.enabled = True
        except Exception:      # noqa: BLE001  无声卡/无 pygame 时静音运行
            self.enabled = False

    def close(self) -> None:
        self.clear()
        if not self.enabled:
            return
        try:
            import pygame

            pygame.mixer.stop()
            pygame.mixer.quit()
        except Exception:      # noqa: BLE001
            pass
        self.enabled = False

    # ---- 供 FpgaLink 调用 ----

    def schedule(self, events) -> None:
        """入队待发事件（不发声）。"""
        if not self.enabled:
            return
        for e in events:
            self._pending.append(
                (int(e.target_time), int(e.target_time) + int(e.duration),
                 int(e.voice_id), int(e.midi_note)))
        self._pending.sort(key=lambda item: item[0])

    def update(self, now_tick: int) -> None:
        """每帧调用：先停到期发声，再起振到期事件。"""
        if not self.enabled:
            return

        # 1) 先停：已经超过 end_tick 的声部
        for voice in [v for v, end in self._active.items() if end <= now_tick]:
            self._stop_voice(voice)

        # 2) 后启：到达 target_tick 的事件（含补偿量）
        due = now_tick + self._comp
        while self._pending and self._pending[0][0] <= due:
            target, end, voice, note = self._pending.pop(0)
            if end <= now_tick:
                continue                     # 已过期（如暂停期间积压），直接丢弃
            self._play_voice(voice, note, end)

    def clear(self) -> None:
        """静音并清空（暂停 / 停止 / 清队列）。"""
        self._pending.clear()
        for voice in list(self._active):
            self._stop_voice(voice)
        self._active.clear()

    def horizon(self, now_tick: int) -> int:
        """队列前沿：仍在等待或仍在发声的事件的最晚结束时刻。"""
        ends = [end for end in self._active.values() if end > now_tick]
        ends.extend(p[1] for p in self._pending if p[1] > now_tick)
        return max(ends) if ends else now_tick

    def depth(self) -> int:
        return len(self._pending) + len(self._active)

    # ---- 内部 ----

    def _stop_voice(self, voice: int) -> None:
        ch = self._channels[voice % len(self._channels)] if self._channels else None
        if ch is not None:
            try:
                ch.stop()
            except Exception:      # noqa: BLE001
                pass
        self._active.pop(voice, None)

    def _play_voice(self, voice: int, note: int, end_tick: int) -> None:
        sound = self._sound_for(note)
        if sound is None:
            return
        ch = self._channels[voice % len(self._channels)]
        try:
            ch.play(sound, loops=-1)          # 整除周期 -> 可无缝循环
        except Exception:      # noqa: BLE001
            return
        self._active[voice] = end_tick

    def _sound_for(self, note: int):
        """按 MIDI 音高合成方波（整数个周期），首次使用时生成并缓存。"""
        cached = self._cache.get(note)
        if cached is not None:
            return cached
        try:
            import pygame
        except Exception:      # noqa: BLE001
            return None

        freq = 440.0 * (2.0 ** ((note - 69) / 12.0))
        freq = min(max(freq, 20.0), self._rate / 2.5)      # 超出奈奎斯特就钳位
        period = self._rate / freq                          # 一个周期的采样数（非整数）
        cycles = max(1, int(round(CONFIG.SIM.AUDIO_NOTE_LEN_S * freq)))
        frames = max(1, int(round(cycles * period)))

        amp = int(max(0.0, min(1.0, CONFIG.SIM.AUDIO_VOLUME)) * 32767)
        out_ch = self._out_channels
        pcm = array.array("h")
        append = pcm.append
        for i in range(frames):
            sample = amp if (i % period) < period * 0.5 else -amp
            for _ in range(out_ch):     # 按实际声道数交织，否则音高会翻倍
                append(sample)

        try:
            sound = pygame.mixer.Sound(buffer=pcm.tobytes())
        except Exception:      # noqa: BLE001
            return None
        self._cache[note] = sound
        return sound
