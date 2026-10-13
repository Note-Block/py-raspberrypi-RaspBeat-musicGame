"""确认退出界面：黑背景 + exitTitle + pressKey，500ms 后才接受输入。"""
from __future__ import annotations

from typing import Optional

from config import CONFIG
from core.events import StateChange
from content.models import InputType, Key, State
from render.framebuffer import Framebuffer
from render.image import blit
from .base import ScreenBase


class ExitConfirmScreen(ScreenBase):
    def __init__(self, ctx, app=None):
        super().__init__(ctx, app)
        self._entered_ms: Optional[int] = None
        self._now_ms = 0

    def enter(self, *args, **kwargs) -> None:
        self._entered_ms = None
        if self.app is not None:
            self.app.stop_all_music()

    def handle_event(self, event) -> Optional[StateChange]:
        if self._entered_ms is None:
            return None
        if self._now_ms - self._entered_ms < CONFIG.TIMING.EXIT_CONFIRM_ARM_DELAY_MS:
            return None
        if event.type is not InputType.DOWN:
            return None
        if event.key is Key.K5:
            return StateChange(to_state=State.SONG_SELECT)
        return StateChange(to_state=State.SHUTDOWN)

    def update(self, now_ms: int) -> None:
        self._now_ms = now_ms
        if self._entered_ms is None:
            self._entered_ms = now_ms

    def render(self, fb: Framebuffer) -> None:
        fb.clear()
        ui = CONFIG.UI
        title = self.ctx.image(CONFIG.PATHS.EXIT_TITLE)
        if title:
            blit(fb, title, *ui.EXIT_TITLE_POS, transparent=True)
        press = self.ctx.image(CONFIG.PATHS.EXIT_PRESS_KEY)
        if press:
            blit(fb, press, *ui.EXIT_PRESS_KEY_POS, transparent=True)
