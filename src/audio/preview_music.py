"""歌曲预览播放器：预览点 -> 曲终，之后整曲循环；带切歌防抖。

循环规则（plan §二十.8）：
- 第 1 遍：preview_start_ms -> 歌曲结束
- 第 2 遍起：歌曲开头 -> 歌曲结束
- RANDOM 项：checkRandom.mid 整曲循环（等价于 preview_start = 0）

切歌防抖（PREVIEW_SWITCH_DEBOUNCE_MS）：
- 选中新歌时不打断正在播放的旧歌，只登记目标
- 目标稳定 200ms 后才真正切换（快速连续翻页时旧歌一直播，不会出现碎片音）
- 目标与当前正在播的歌曲相同时不做任何事（保持连续）
"""
from __future__ import annotations

from typing import Dict, List, Optional

from config import CONFIG, ms_to_tick, tick_to_ms
import game_log
from content.models import AudioEvent, SongPackage
from audio.loop_music import load_midi_events
from audio.song_stream import SongStreamPlayer
from audio.voice_allocator import allocate_voices
from hardware.fpga_events import FpgaStatus
from hardware.fpga_link import FpgaLink


class PreviewPlan:
    """一首歌的预览循环计划（事件为整曲绝对 tick）。"""

    def __init__(self, events: List[AudioEvent], total_tick: int, preview_start_tick: int) -> None:
        self.all_events = sorted(events, key=lambda e: (e.target_time, e.sequence))
        self.total_tick = max(1, total_tick)
        ps = max(0, min(preview_start_tick, self.total_tick - 1))
        self.preview_start_tick = ps
        self.first_duration = self.total_tick - ps
        # 第 1 遍：只播预览点之后开始的音符
        self.first_events = [e for e in self.all_events if e.target_time >= ps]

    @property
    def valid(self) -> bool:
        return bool(self.first_events) or bool(self.all_events)


def build_plan(package: SongPackage) -> PreviewPlan:
    events = allocate_voices(list(package.music_notes))
    return PreviewPlan(events, ms_to_tick(package.total_ms),
                       ms_to_tick(package.meta.preview_start_ms))


def build_random_plan() -> Optional[PreviewPlan]:
    """RANDOM 项：整曲循环 checkRandom.mid（preview_start = 0）。"""
    events, loop_tick = load_midi_events(CONFIG.PATHS.MENU_CHECK_RANDOM)
    if not events or loop_tick <= 0:
        return None
    return PreviewPlan(events, loop_tick, 0)


def build_plans(packages: List[SongPackage]) -> Dict[str, PreviewPlan]:
    """预加载所有歌曲的预览计划（开机时一次算好，切歌零延迟）。"""
    plans: Dict[str, PreviewPlan] = {}
    for pkg in packages:
        plans[pkg.song_id] = build_plan(pkg)
    rnd = build_random_plan()
    if rnd is not None:
        plans["RANDOM"] = rnd
    return plans


class PreviewMusicPlayer:
    """单实例：任意时刻最多一首预览在播。"""

    def __init__(self, fpga_link: FpgaLink, plans: Optional[Dict[str, PreviewPlan]] = None,
                 mute: bool = False) -> None:
        self.fpga = fpga_link
        self.plans = plans or {}
        self.mute = mute
        self.active = False
        self.song_id: Optional[str] = None
        self._plan: Optional[PreviewPlan] = None
        self._pending_id: Optional[str] = None
        self._pending_due_ms = 0
        self.events: List[AudioEvent] = []
        self.cursor = 0
        self._phase = 0
        self.high_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_HIGH_MS)
        self.low_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_LOW_MS)
        # 尾奏接管模式：关卡音乐流继续播（视为预览第一遍），播完后循环。
        self._stream: Optional[SongStreamPlayer] = None

    # ---- 选择 ----

    def select(self, song_id: str, now_ms: int) -> None:
        """请求切换到某首歌的预览（防抖：不打断当前播放）。"""
        if self.active and self.song_id == song_id:
            self._pending_id = None      # 已在这首：保持连续，取消待切换
            return
        if self._pending_id == song_id:
            return                       # 已在等待同一首：不重置计时
        self._pending_id = song_id
        self._pending_due_ms = now_ms + CONFIG.TIMING.PREVIEW_SWITCH_DEBOUNCE_MS

    def takeover(self, stream: SongStreamPlayer, song_id: str) -> None:
        """接管关卡音乐流：继续播到尾奏结束，之后循环接入。

        要求：预览当前未激活（进入关卡时已 stop）。接管不重置 FPGA 计时器，
        音乐流锚定在关卡开始的 game_tick 上，无缝续播。
        """
        self._stream = stream
        self._plan = None
        self.song_id = song_id
        self.active = True
        self._pending_id = None
        self.events = []
        self.cursor = 0
        self._phase = 0
        if self.mute and not stream.mute:
            stream.mute = True
        game_log.log_preview_mode_outro(song_id)

    def stop(self) -> None:
        """立即停止（含取消待切换）。"""
        self.active = False
        self.song_id = None
        self._plan = None
        self._pending_id = None
        self.events = []
        self.cursor = 0
        self._phase = 0
        if self._stream is not None:
            self._stream.stop()
            self._stream = None
        self.fpga.stop_game()
        self.fpga.clear_audio()

    # ---- 主循环 ----

    def update(self, now_ms: int, status: FpgaStatus) -> None:
        if self._pending_id is not None and now_ms >= self._pending_due_ms:
            target = self._pending_id
            self._pending_id = None
            if not (self.active and self.song_id == target):
                self._switch_to(target)
        if not self.active:
            return
        now_tick = status.game_tick
        if self._stream is not None:
            # 尾奏接管：喂关卡音乐流；播完循环接入
            # （普通歌=歌曲开头整曲循环；RANDOM=checkRandom 循环）
            self._stream.update(now_tick, status)
            if self._stream.finished:
                sid = self.song_id
                self._stream = None
                game_log.log_preview_outro_to_loop()
                self._switch_to(sid, from_head=(sid != "RANDOM"))
            return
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

    def _switch_to(self, song_id: str, start_phase: int = 0, from_head: bool = False) -> None:
        if self._stream is not None:
            self._stream.stop()          # 切歌打断尾奏接管
            self._stream = None
        plan = self.plans.get(song_id)
        if plan is None or not plan.valid:
            # 没有可播内容：停掉当前，保持静音
            self.stop()
            return
        if from_head:
            # 尾奏播完：循环接入歌曲开头（整曲循环）
            plan = PreviewPlan(plan.all_events, plan.total_tick, 0)
        self.fpga.stop_game()
        self.fpga.clear_audio()
        self._plan = plan
        self.song_id = song_id
        self.events = []
        self.cursor = 0
        self._phase = start_phase
        self.fpga.start_game()     # game_tick 从 0 起 = 预览相对时间 0
        self.active = True
        if plan.preview_start_tick > 0 and not from_head:
            game_log.log_preview_mode_point(
                song_id, round(tick_to_ms(plan.preview_start_tick) / 1000.0, 1))
        else:
            game_log.log_preview_mode_loop(song_id)

    def _ensure_events(self, upto: int) -> None:
        """按阶段把事件摊平：阶段 0 = 预览点到曲终，阶段 k>=1 = 整曲。"""
        plan = self._plan
        if plan is None:
            return
        while True:
            if self._phase == 0:
                phase_start = 0
                shift = -plan.preview_start_tick
                base = plan.first_events
                duration = plan.first_duration
            else:
                k = self._phase - 1
                phase_start = plan.first_duration + k * plan.total_tick
                shift = phase_start
                base = plan.all_events
                duration = plan.total_tick
            if phase_start > upto:
                return
            for e in base:
                self.events.append(AudioEvent(
                    target_time=e.target_time + shift,
                    voice_id=e.voice_id,
                    midi_note=e.midi_note,
                    duration=e.duration,
                    sequence=e.sequence,
                ))
            self._phase += 1
            if duration <= 0:
                return
