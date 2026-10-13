"""FPGA -> Pi 的事件/状态对象。"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FpgaStatus:
    system_tick: int = 0
    game_tick: int = 0
    audio_horizon: int = 0      # 已入队最后事件时间
    audio_depth: int = 0        # 队列中剩余事件数
    crc_errors: int = 0
    fifo_overflow: int = 0
    input_overflow: int = 0
