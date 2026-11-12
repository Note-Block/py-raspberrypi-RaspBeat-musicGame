"""渲染快照：Game/Screen 把需要显示的数据整理为不可变 snapshot，Renderer 只读。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from content.models import Grade, JudgmentDisplay, LifeState, NoteType, VisualState


@dataclass(frozen=True)
class NoteRenderInfo:
    """单颗谱面音符的渲染信息。"""
    note_id: int
    lane: int
    note_type: NoteType
    head_time: int
    tail_time: Optional[int]
    visual_state: VisualState
    life_state: LifeState = LifeState.ACTIVE


@dataclass(frozen=True)
class BreakOverlayState:
    """休息倒计时遮盖的当前状态（GameSession 每帧计算，渲染层只读）。

    remaining_tick / total_tick：剩余与总时长（游戏 tick）。
    fade："in" 淡入中 / "out" 淡出中 / "none" 无动画（完全遮盖）。
    fade_elapsed_ms：淡入/淡出已进行时长（0 = 动画起点）。
    """
    remaining_tick: int
    total_tick: int
    fade: str = "none"
    fade_elapsed_ms: int = 0


@dataclass(frozen=True)
class GameplaySnapshot:
    score: int
    grade: Grade
    health: int
    combo: int
    accuracy: int                # 实时准确率显示值（整数百分比，floor；首个判定前 100）
    song_time_tick: int          # 原始游戏时间（音符渲染/判定显示用）
    song_total_tick: int
    song_title: str
    notes: Tuple[NoteRenderInfo, ...]
    judgments: Tuple[JudgmentDisplay, ...]
    # 负时间/休息倒计时
    song_elapsed_tick: int = 0            # 相对第一个 key 的歌曲时间（前奏为负）
    overlay: Optional[BreakOverlayState] = None
