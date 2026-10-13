"""暂停界面：白色背景 + 分隔线 + 标题 + 选项 + 箭头。"""
from __future__ import annotations

from typing import Optional

from config import CONFIG
from core.events import StateChange
from content.models import InputType, Key, State
from render.framebuffer import Framebuffer
from render.image import blit
from render.primitives import line, rect
from .base import ScreenBase

OPTIONS = ["CONTINUE", "REPLAY", "BACK_TO_MENU"]


class PauseScreen(ScreenBase):
    def __init__(self, ctx, app=None):
        super().__init__(ctx, app)
        self.index = 0

    def enter(self, *args, **kwargs) -> None:
        self.index = 0
        if self.app is not None:
            self.app.pause_game_music()

    def handle_event(self, event) -> Optional[StateChange]:
        if event.type is not InputType.DOWN:
            return None
        if event.key is Key.K1:
            self.index = min(len(OPTIONS) - 1, self.index + 1)
        elif event.key is Key.K4:
            self.index = max(0, self.index - 1)
        elif event.key in (Key.K2, Key.K3):
            choice = OPTIONS[self.index]
            if choice == "CONTINUE":
                return StateChange(to_state=State.PLAYING, payload={"command": "continue"})
            if choice == "REPLAY":
                return StateChange(to_state=State.GAME_PREPARE, payload={"replay": True})
            return StateChange(to_state=State.SONG_SELECT, payload={"command": "back"})
        return None

    def update(self, now_ms: int) -> None:
        pass

    def render(self, fb: Framebuffer) -> None:
        ui = CONFIG.UI
        # 白色暂停背景
        rect(fb, *ui.PAUSE_BG_P1, *ui.PAUSE_BG_P2, 1)
        # 分隔线
        line(fb, 1, ui.PAUSE_DIVIDER_Y, 128, ui.PAUSE_DIVIDER_Y, 0)
        title = self.ctx.image(CONFIG.PATHS.PAUSE_TITLE)
        if title:
            blit(fb, title, *ui.PAUSE_TITLE_POS, transparent=True)
        option = self.ctx.image(CONFIG.PATHS.PAUSE_OPTION)
        if option:
            blit(fb, option, *ui.PAUSE_OPTION_POS, transparent=True)
        arrow = self.ctx.image(CONFIG.PATHS.PAUSE_CHECK_ARROW)
        if arrow:
            pos = ui.PAUSE_ARROW_POS[OPTIONS[self.index]]
            blit(fb, arrow, *pos, transparent=True)
