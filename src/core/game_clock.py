"""游戏时钟：管理从 FPGA 获取的 System/Game Time，提供只读 current_game_tick。

不得自行用 time.time() 代替 FPGA 时间。FPGA 是唯一时间权威。
"""
from __future__ import annotations

from typing import Optional


class GameClock:
    def __init__(self) -> None:
        self._system_tick: int = 0
        self._game_tick: int = 0
        self._running: bool = False

    def update_system_tick(self, tick: int) -> None:
        self._system_tick = tick

    def set_game_tick(self, tick: int) -> None:
        self._game_tick = tick

    @property
    def system_tick(self) -> int:
        return self._system_tick

    @property
    def current_game_tick(self) -> int:
        return self._game_tick

    @property
    def running(self) -> bool:
        return self._running

    def start(self) -> None:
        self._game_tick = 0
        self._running = True

    def pause(self) -> None:
        self._running = False

    def resume(self) -> None:
        self._running = True

    def reset(self) -> None:
        self._game_tick = 0
        self._running = False
