"""输入匹配器：维护每 lane 的未完成判定单元，DOWN 优先服务最早未完成的 Head。

- DOWN：匹配该 lane 最早的、尚未判定且未失效的 Head（SINGLE 或 HEAD）。
- UP：只匹配当前 HOLDING 的长键 Tail。
- 不修改 Health/Score，只返回匹配到的 JudgmentUnit（或 None）。
"""
from __future__ import annotations

from collections import deque
from typing import Deque, Dict, List, Optional, Tuple

from content.models import ChartNote, JudgmentKind, JudgmentType, JudgmentUnit, NoteType
from .judge import EARLY_IGNORE_TICK


def build_units(chart_notes: List[ChartNote]) -> List[JudgmentUnit]:
    """谱面 -> 判定单元列表（长键拆成 HEAD + TAIL 两个）。"""
    units: List[JudgmentUnit] = []
    unit_id = 0
    for note in chart_notes:
        if note.type is NoteType.SINGLE:
            units.append(JudgmentUnit(
                unit_id=unit_id, note_id=note.note_id, lane=note.lane,
                kind=JudgmentKind.SINGLE, target_time=note.head_time,
            ))
            unit_id += 1
        else:
            units.append(JudgmentUnit(
                unit_id=unit_id, note_id=note.note_id, lane=note.lane,
                kind=JudgmentKind.HEAD, target_time=note.head_time,
            ))
            unit_id += 1
            units.append(JudgmentUnit(
                unit_id=unit_id, note_id=note.note_id, lane=note.lane,
                kind=JudgmentKind.TAIL, target_time=note.tail_time,
            ))
            unit_id += 1
    return units


class InputMatcher:
    """每 lane 的判定单元队列与 HOLDING 长键状态。"""

    def __init__(self, units: List[JudgmentUnit]):
        self._pending_heads: Dict[int, Deque[JudgmentUnit]] = {lane: deque() for lane in range(1, 5)}
        self._tail_by_note: Dict[int, JudgmentUnit] = {}
        self._active_tail: Dict[int, Optional[JudgmentUnit]] = {lane: None for lane in range(1, 5)}

        for unit in units:
            if unit.kind is JudgmentKind.TAIL:
                self._tail_by_note[unit.note_id] = unit
        for unit in sorted(units, key=lambda u: (u.lane, u.target_time, u.unit_id)):
            if unit.kind in (JudgmentKind.SINGLE, JudgmentKind.HEAD):
                self._pending_heads[unit.lane].append(unit)

    # ---- 查询 ----

    def is_holding(self, lane: int) -> bool:
        return self._active_tail.get(lane) is not None

    def active_tail(self, lane: int) -> Optional[JudgmentUnit]:
        return self._active_tail.get(lane)

    def pending_heads(self, lane: int) -> List[JudgmentUnit]:
        return list(self._pending_heads.get(lane, ()))

    def get_tail(self, note_id: int) -> Optional[JudgmentUnit]:
        return self._tail_by_note.get(note_id)

    # ---- 匹配 ----

    def match_down(self, lane: int, down_tick: int) -> Optional[JudgmentUnit]:
        """返回应接受该 DOWN 的 Head 单元；无候选或 HOLDING 中返回 None。"""
        if self._active_tail.get(lane) is not None:
            return None  # 长键 HOLDING 中，重新按下不触发任何判定
        heads = self._pending_heads.get(lane)
        if not heads:
            return None
        head = heads[0]
        if down_tick - head.target_time < -EARLY_IGNORE_TICK:
            return None  # 过早，忽略
        return head

    def match_up(self, lane: int, up_tick: int) -> Optional[JudgmentUnit]:
        """返回应接受该 UP 的 Tail 单元；无 HOLDING 长键返回 None。"""
        return self._active_tail.get(lane)

    # ---- 状态推进 ----

    def resolve_head(self, unit: JudgmentUnit, result: JudgmentType) -> Optional[JudgmentUnit]:
        """记录 Head/SINGLE 判定结果；长键 Head 成功则进入 HOLDING 并返回 Tail 单元。"""
        unit.judgment_state = result
        lane = unit.lane
        heads = self._pending_heads.get(lane)
        if heads and heads[0] is unit:
            heads.popleft()
        else:
            # 安全移除（正常不会走到这里）
            try:
                heads.remove(unit)
            except ValueError:
                pass

        if unit.kind is JudgmentKind.HEAD and result in (JudgmentType.PURE, JudgmentType.FAR):
            tail = self._tail_by_note.get(unit.note_id)
            self._active_tail[lane] = tail
            return tail
        return None

    def resolve_tail(self, unit: JudgmentUnit, result: JudgmentType) -> None:
        """记录 Tail 判定结果并退出 HOLDING。"""
        unit.judgment_state = result
        lane = unit.lane
        if self._active_tail.get(lane) is unit:
            self._active_tail[lane] = None

    def force_lost_tail(self, note_id: int) -> Optional[JudgmentUnit]:
        """Head LOST 时立即把对应 Tail 判 LOST 并退出 HOLDING。"""
        tail = self._tail_by_note.get(note_id)
        if tail is not None and tail.judgment_state is None:
            tail.judgment_state = JudgmentType.LOST
            if self._active_tail.get(tail.lane) is tail:
                self._active_tail[tail.lane] = None
        return tail
