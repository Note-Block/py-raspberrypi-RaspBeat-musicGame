"""主标题界面：title.png + Press Any Key 闪烁 + titleMusic 循环。"""
from __future__ import annotations

from typing import Optional

from config import CONFIG
import game_log
from core.events import StateChange
from content.models import InputType, State
from render.framebuffer import Framebuffer
from render.image import blit
from .base import ScreenBase


class TitleScreen(ScreenBase):
    def __init__(self, ctx, app=None):
        super().__init__(ctx, app)
        self._entered_ms: Optional[int] = None
        self._now_ms = 0

    def enter(self, *args, **kwargs) -> None:
        self._entered_ms = None
        game_log.log_title_enter()
        if self.app is not None:
            self.app.start_title_music()

    def handle_event(self, event) -> Optional[StateChange]:
        if event.type is InputType.DOWN:
            # 标题音乐不停：继续播到门完全关上（on_transition SONG_SELECT 时停）
            game_log.log_title_key()
            return StateChange(to_state=State.SONG_SELECT)
        return None

    def update(self, now_ms: int) -> None:
        if self._entered_ms is None:
            self._entered_ms = now_ms
        self._now_ms = now_ms

    def render(self, fb: Framebuffer) -> None:
        fb.clear()
        ui = CONFIG.UI
        title = self.ctx.image(CONFIG.PATHS.TITLE_IMG)
        if title:
            blit(fb, title, *ui.TITLE_IMG_POS)

        # Press Any Key：周期 200ms，亮 150ms，灭 50ms
        now = self._now_ms
        period = CONFIG.TIMING.TITLE_FLASH_PERIOD_MS
        on = CONFIG.TIMING.TITLE_FLASH_ON_MS
        if (now % period) < on:
            press = self.ctx.image(CONFIG.PATHS.PRESS_ANY_KEY)
            if press:
                blit(fb, press, *ui.PRESS_ANY_KEY_POS)
