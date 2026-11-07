"""休息倒计时遮盖组件：遮盖图 + 两位倒计时数字 + 条形（含淡入/淡出动画）。

- 遮盖图像贴屏幕左下角（左下角对齐屏幕左下角），数字/条形坐标以遮盖左下角为参考系，
  动画时整体随遮盖移动。
- 淡出：整体下移 22px（全部出屏），CUBIC_OUT，1000ms；淡入反向。
- 数字 = ceil(剩余秒数)，scoreNumFont，两位 0 占位（01..99）。
- 条形：100% = (1,3)-(128,5)，0% = (64,3)-(65,5)；两端向中心线性缩短。
"""
from __future__ import annotations

import math

from config import CONFIG, tick_to_ms
from render.framebuffer import Framebuffer
from render.image import blit
from render.primitives import rect
from render.render_snapshot import BreakOverlayState
from render.text_layout import draw_text


def _cubic_out(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 1.0 - (1.0 - u) ** 3


class BreakOverlay:
    def __init__(self, ctx) -> None:
        self.ctx = ctx

    def _offset_px(self, state: BreakOverlayState) -> int:
        """遮盖整体向下偏移的像素数（0=完全遮盖，SHIFT=完全出屏）。"""
        total_ms = CONFIG.TIMING.BREAK_FADE_MS
        shift = CONFIG.TIMING.BREAK_FADE_SHIFT_PX
        if state.fade == "in":
            u = min(1.0, state.fade_elapsed_ms / total_ms)
            return round(shift * (1.0 - _cubic_out(u)))
        if state.fade == "out":
            u = min(1.0, state.fade_elapsed_ms / total_ms)
            return round(shift * _cubic_out(u))
        return 0

    def render(self, fb: Framebuffer, state: BreakOverlayState) -> None:
        if state is None or state.total_tick <= 0:
            return
        img = self.ctx.image(CONFIG.PATHS.GAME_BREAK_BG)
        if img is None:
            return
        ui = CONFIG.UI
        offset = self._offset_px(state)
        if offset >= CONFIG.TIMING.BREAK_FADE_SHIFT_PX:
            return                      # 完全出屏

        # 1) 遮盖图像（屏幕左下角 (1,1)，整体下移 offset）
        blit(fb, img, 1, 1 - offset)

        # 2) 两位倒计时数字（ceil 剩余秒数，0 占位）
        rem_ms = tick_to_ms(max(0, state.remaining_tick))
        secs = max(0, min(99, math.ceil(rem_ms / 1000.0)))
        num = self.ctx.font_score_num
        draw_pos = [
            (str(secs // 10), ui.BREAK_DIGIT_TENS_POS),
            (str(secs % 10), ui.BREAK_DIGIT_ONES_POS),
        ]
        for text, (x, y) in draw_pos:
            draw_text(fb, text, num, x, y - offset)

        # 3) 条形：progress = 剩余/总时长，两端向中心线性缩短
        p = max(0.0, min(1.0, state.remaining_tick / state.total_tick))
        x100a, y100a = ui.BREAK_BAR_100_P1
        x100b, y100b = ui.BREAK_BAR_100_P2
        x0a, _ = ui.BREAK_BAR_0_P1
        x0b, _ = ui.BREAK_BAR_0_P2
        left = round(x0a + (x100a - x0a) * p)
        right = round(x0b + (x100b - x0b) * p)
        rect(fb, left, y100a - offset, right, y100b - offset, 1)
