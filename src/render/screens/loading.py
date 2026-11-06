"""加载画面：进度条 + 标题。不负责文件加载业务。"""
from __future__ import annotations

from typing import Optional

from config import CONFIG
from core.events import StateChange
from content.models import State
from render.framebuffer import Framebuffer
from render.image import blit
from render.primitives import rect
from .base import ScreenBase


class LoadingScreen(ScreenBase):
    def handle_event(self, event) -> Optional[StateChange]:
        # 加载阶段不处理输入
        return None

    def update(self, now_ms: int) -> None:
        pass

    def render(self, fb: Framebuffer) -> None:
        fb.clear()
        ui = CONFIG.UI
        img = self.ctx.image(CONFIG.PATHS.LOAD_IMG)
        if img:
            blit(fb, img, *ui.LOADING_TITLE_POS)
        bar = self.ctx.image(CONFIG.PATHS.LOAD_BAR)
        if bar:
            blit(fb, bar, *ui.LOADBAR_FRAME_POS)

        progress = getattr(self.app, "load_display", None)
        if progress is None:
            progress = getattr(self.app, "load_progress", 0.0) if self.app else 0.0
        progress = max(0.0, min(1.0, progress))
        fill_width = int(round(126 * progress))
        if fill_width > 0:
            rect(fb, 2, 2, 2 + fill_width - 1, 4, 1)
