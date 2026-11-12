"""RaspBeat 核心数据模型。

所有业务对象只允许在此定义一次，其他模块 import 这些类型。

时间单位约定：
- MIDI tick：MIDI 文件内部的 tick（如 96/四分音符）。
- Game tick：游戏逻辑时间单位，1 tick = 100 us，1 s = 10000 tick。
  本文件中所有 *_time / head_time / tail_time / target_time 均为 Game tick（int）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, IntEnum
from pathlib import Path
from typing import List, Optional, Tuple


class NoteType(Enum):
    """谱面音符类型。"""
    SINGLE = "SINGLE"
    LONG = "LONG"


class JudgmentKind(Enum):
    """判定单元类型。单键=1 个 SINGLE；长键=HEAD + TAIL 两个。"""
    SINGLE = "SINGLE"
    HEAD = "HEAD"
    TAIL = "TAIL"


class JudgmentType(Enum):
    """单个判定单元的结果。"""
    PURE = "PURE"
    FAR = "FAR"
    LOST = "LOST"


class InputType(IntEnum):
    """输入事件类型，值直接对应 SPI 线上编码。"""
    DOWN = 1
    UP = 2


class Key(IntEnum):
    """按键编号，值直接对应 SPI 线上编码。"""
    K1 = 1
    K2 = 2
    K3 = 3
    K4 = 4
    K5 = 5


class Grade(Enum):
    """分数评分。排序 S > A > B > C > D 由 gameplay/grade.py 定义。"""
    D = "D"
    C = "C"
    B = "B"
    A = "A"
    S = "S"


class Status(Enum):
    """通关状态。排序 P > F > C > L 由 gameplay/status.py 定义。"""
    L = "L"
    C = "C"
    F = "F"
    P = "P"


class State(Enum):
    """主状态机状态。"""
    BOOT = "BOOT"
    LOADING = "LOADING"
    TITLE = "TITLE"
    SONG_SELECT = "SONG_SELECT"
    GAME_PREPARE = "GAME_PREPARE"
    PLAYING = "PLAYING"
    PAUSE = "PAUSE"
    RESULT = "RESULT"
    EXIT_CONFIRM = "EXIT_CONFIRM"
    SHUTDOWN = "SHUTDOWN"


class LifeState(Enum):
    """谱面音符的判定生命周期。"""
    ACTIVE = "ACTIVE"        # 等待判定
    HOLDING = "HOLDING"      # 长键 Head 已判定，等待 Tail
    INVALID = "INVALID"      # 已 LOST，不再接受判定


class VisualState(Enum):
    """谱面音符的渲染状态（Renderer 只读）。"""
    ACTIVE = "ACTIVE"        # 实心下落
    HIT_REMOVE = "HIT_REMOVE"  # 判定成功，移除
    LOST = "LOST"            # LOST 棋盘填充继续下落
    OFFSCREEN = "OFFSCREEN"  # 完全离开屏幕


@dataclass(frozen=True)
class SongMeta:
    """歌曲展示/加载元数据。不含 BPM（BPM 来自 MIDI）。"""
    song_id: str
    title: str
    artist: str
    chart_author: str
    preview_start_ms: int
    preview_end_ms: Optional[int]
    midi_path: Path
    json_path: Path
    cover_path: Path


@dataclass
class TempoMap:
    """MIDI Tempo Map：tick -> 现实时间（ms）换算。

    tempo_events: 按 MIDI tick 升序的 (tick, tempo_us_per_beat)。
    """
    ticks_per_beat: int
    tempo_events: List[Tuple[int, int]]
    total_ticks: int = 0

    def __post_init__(self) -> None:
        if not self.tempo_events:
            self.tempo_events = [(0, 500000)]  # MIDI 默认 120 BPM
        self.tempo_events = sorted(self.tempo_events, key=lambda e: e[0])
        self._event_ticks = [e[0] for e in self.tempo_events]
        # 前缀和：每个 tempo event 处累计的 ms
        self._prefix_ms: List[Tuple[int, float]] = []
        ms = 0.0
        prev_tick = 0
        prev_tempo = self.tempo_events[0][1]
        for tick, tempo in self.tempo_events:
            ms += (tick - prev_tick) * prev_tempo / (self.ticks_per_beat * 1000.0)
            self._prefix_ms.append((tick, ms))
            prev_tick = tick
            prev_tempo = tempo

    @property
    def first_bpm(self) -> float:
        return 60000000.0 / self.tempo_events[0][1]

    def tick_to_ms(self, tick: int) -> float:
        """MIDI tick -> 现实时间 ms。"""
        import bisect
        if tick <= self._event_ticks[0]:
            return tick * self.tempo_events[0][1] / (self.ticks_per_beat * 1000.0)
        i = bisect.bisect_right(self._event_ticks, tick) - 1
        base_tick, base_ms = self._prefix_ms[i]
        tempo = self.tempo_events[i][1]
        return base_ms + (tick - base_tick) * tempo / (self.ticks_per_beat * 1000.0)

    @property
    def total_ms(self) -> float:
        return self.tick_to_ms(self.total_ticks)


@dataclass(frozen=True)
class MusicNote:
    """音乐轨道音符（进入 8 Voice 分配）。时间均为 Game tick。"""
    start_time: int
    end_time: int
    midi_note: int
    track_index: int
    channel: int
    source_index: int
    start_tick: int = 0   # MIDI tick（调试/稳定排序用）
    end_tick: int = 0     # MIDI tick

    @property
    def duration(self) -> int:
        return self.end_time - self.start_time


@dataclass
class ChartNote:
    """谱面音符。lane 1~4 对应 T1~T4 / K1~K4。时间均为 Game tick。"""
    note_id: int
    lane: int
    type: NoteType
    head_time: int
    tail_time: Optional[int] = None
    head_judgment_state: Optional[JudgmentType] = None
    tail_judgment_state: Optional[JudgmentType] = None
    life_state: LifeState = LifeState.ACTIVE
    visual_state: VisualState = VisualState.ACTIVE


@dataclass
class JudgmentUnit:
    """判定单元。长键拆成 HEAD/TAIL 两个单元。target_time 为 Game tick。"""
    unit_id: int
    note_id: int
    lane: int
    kind: JudgmentKind
    target_time: int
    judgment_state: Optional[JudgmentType] = None
    matched_input_timestamp: Optional[int] = None


@dataclass(frozen=True)
class JudgmentDisplay:
    """每次 PURE/FAR/LOST 立即生成的判定显示事件（四个轨道独立）。"""
    lane: int
    result: JudgmentType
    expire_time: int  # Game tick


@dataclass(frozen=True)
class AudioEvent:
    """已分配 Voice 的音频事件（Pi -> FPGA）。时间均为 Game tick。"""
    target_time: int
    voice_id: int          # 0~7
    midi_note: int         # 0~127
    duration: int
    sequence: int


@dataclass(frozen=True)
class InputEvent:
    """FPGA -> Pi 的输入事件。game_tick 为 Game tick（FPGA 时间戳）。"""
    key: Key
    type: InputType
    game_tick: int
    sequence: int
    system_tick: int = 0   # 调试字段


@dataclass(frozen=True)
class GameResult:
    """一次关卡的最终结果（不可变）。"""
    song_id: str
    score: int
    grade: Grade
    status: Status
    pure: int
    far: int
    lost: int
    accuracy: float
    max_combo: int
    health_history: Tuple[Tuple[int, int], ...]  # (second, health)
    completed_at: str
    accuracy_history: Tuple[Tuple[int, int], ...] = ()  # (second, accuracy 整数百分比)

    @property
    def total_judgments(self) -> int:
        return self.pure + self.far + self.lost


@dataclass(frozen=True)
class BreakSpan:
    """track9 中场休息：note_on=休息开始，note_off=休息结束。时间均为 Game tick。"""
    start_time: int
    end_time: int
    track_index: int
    source_index: int
    start_tick: int = 0   # MIDI tick（调试/排序用）
    end_tick: int = 0

    @property
    def duration(self) -> int:
        return self.end_time - self.start_time


@dataclass(frozen=True)
class SongPackage:
    """一首歌加载/验证后的完整包，供 GameSession 直接使用。"""
    meta: SongMeta
    tempo_map: TempoMap
    music_notes: Tuple[MusicNote, ...]
    chart_notes: Tuple[ChartNote, ...]
    bpm: float
    breaks: Tuple[BreakSpan, ...] = ()

    @property
    def song_id(self) -> str:
        return self.meta.song_id

    @property
    def total_ms(self) -> float:
        return self.tempo_map.total_ms
