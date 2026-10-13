"""Screen 基类与渲染上下文。

所有 Screen 继承 ScreenBase。Screen 不直接访问 SPI/I2C，只通过 context 提供的服务。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from config import CONFIG
from render.font import Font
from render.image import Bitmap, load_bitmap


@dataclass
class RenderContext:
    """屏幕渲染所需的字体与图片资源（懒加载）。"""

    def __post_init__(self) -> None:
        self.font_3x4 = Font(CONFIG.FONTS.FONT_3X4_DIR, 3, 4, CONFIG.FONTS.FONT_3X4_CHARS)
        self.font_big = Font(CONFIG.FONTS.FONT_BIG_DIR, 5, 5, CONFIG.FONTS.FONT_BIG_CHARS)
        self.font_score_big = Font(CONFIG.FONTS.FONT_SCORE_BIG_DIR, 11, 14, CONFIG.FONTS.FONT_SCORE_BIG_CHARS)
        self.font_score_num = Font(CONFIG.FONTS.FONT_SCORE_NUM_DIR, 5, 9, CONFIG.FONTS.FONT_SCORE_NUM_CHARS)
        self._img_cache: dict = {}

    def image(self, path: Path) -> Optional[Bitmap]:
        if path not in self._img_cache:
            self._img_cache[path] = load_bitmap(path) if path.exists() else None
        return self._img_cache[path]


class ScreenBase:
    """所有 Screen 的基类。"""

    def __init__(self, ctx: RenderContext, app: Any = None) -> None:
        self.ctx = ctx
        self.app = app

    def enter(self, *args, **kwargs) -> None:
        """进入本状态时调用一次。"""

    def handle_event(self, event) -> Optional[str]:
        """处理输入事件，返回新状态名（或 None 保持当前状态）。"""
        return None

    def update(self, now_ms: int):
        """每帧更新（基于单调时间）。可返回 StateChange 触发状态迁移。"""
        return None

    def render(self, fb) -> None:
        """把本屏绘制到 framebuffer。"""

    def exit(self) -> None:
        """离开本状态时调用。"""
