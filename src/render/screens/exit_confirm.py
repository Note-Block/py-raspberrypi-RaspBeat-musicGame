"""确认退出界面：黑背景 + exitTitle + pressKey。

开门瞬间武装：此后 EXIT_CONFIRM_ARM_DELAY_MS（1s）内 K1~K5 无效，
之后 K1~K4 返回游戏（SONG_SELECT），K5 确认退出（SHUTDOWN）。
"""
from __future__ import annotations

from typing import Optional

from config import CONFIG
import game_log
from core.events import StateChange
from content.models import InputType, Key, State
from render.framebuffer import Framebuffer
from render.image import blit
from .base import ScreenBase


class ExitConfirmScreen(ScreenBase):
    def __init__(self, ctx, app=None):
        super().__init__(ctx, app)
        self._armed_ms: Optional[int] = None   # 开门瞬间时间戳；None = 未武装
        self._now_ms = 0

    def enter(self, *args, **kwargs) -> None:
        self._armed_ms = None
        game_log.log_exit_enter()
        if self.app is not None:
            self.app.stop_all_music()

    def arm(self, now_ms: int) -> None:
        """开门瞬间由 Runtime 调用：从此刻起 ARM_DELAY 内按键无效。"""
        self._armed_ms = now_ms
        game_log.log_exit_armed()

    def handle_event(self, event) -> Optional[StateChange]:
        if self._armed_ms is None:
            return None
        # 事件先于 screen.update 处理，用 Runtime 每步开头的时间戳（无滞后）
        now_ms = self.app._now_ms if self.app is not None else self._now_ms
        if now_ms - self._armed_ms < CONFIG.TIMING.EXIT_CONFIRM_ARM_DELAY_MS:
            return None
        if event.type is not InputType.DOWN:
            return None
        if event.key is Key.K5:
            game_log.log_exit_shutdown()
            return StateChange(to_state=State.SHUTDOWN)
        game_log.log_exit_return()
        return StateChange(to_state=State.SONG_SELECT)

    def update(self, now_ms: int) -> None:
        self._now_ms = now_ms

    def render(self, fb: Framebuffer) -> None:
        fb.clear()
        ui = CONFIG.UI
        title = self.ctx.image(CONFIG.PATHS.EXIT_TITLE)
        if title:
            blit(fb, title, *ui.EXIT_TITLE_POS)
        press = self.ctx.image(CONFIG.PATHS.EXIT_PRESS_KEY)
        if press:
            blit(fb, press, *ui.EXIT_PRESS_KEY_POS)
