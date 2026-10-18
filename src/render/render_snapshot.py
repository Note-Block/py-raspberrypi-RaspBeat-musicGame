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
class GameplaySnapshot:
    score: int
    grade: Grade
    health: int
    combo: int
    song_time_tick: int
    song_total_tick: int
    song_title: str
    notes: Tuple[NoteRenderInfo, ...]
    judgments: Tuple[JudgmentDisplay, ...]
