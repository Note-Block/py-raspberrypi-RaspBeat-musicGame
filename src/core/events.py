"""全局事件类型。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict

from content.models import State


@dataclass(frozen=True)
class StateChange:
    """状态迁移（Screen handle_event 返回）。"""
    to_state: State
    payload: Dict[str, Any] = field(default_factory=dict)
