"""滑动门过场动画（可复用组件）。

L/R 两张门图从两侧合拢（关闭）或移开（打开）：
- 关闭状态：L 的左下角像素在屏幕左下角 (1,1)；R 的右上角像素在屏幕右上角 (128,64)。
- 打开：L 向左移出 OPEN_OFFSET_L_PX，R 向右移出 OPEN_OFFSET_R_PX（config.DOOR）。
- 缓动：打开 QUINTIC_IN（慢变快）；关闭 QUINTIC_OUT（快变慢）。

用法：
    door = SlidingDoor(ctx)      # ctx 提供 image(path) 加载位图
    door.close_now()             # 直接盖上（加载前）
    door.start_open(now_ms)      # 开门动画开始（此时即可开始关卡/结算 BGM）
    door.update(now_ms)          # 每帧推进
    door.render(fb)              # 每帧叠加绘制（全开时不绘制任何内容）
"""
from __future__ import annotations

from config import CONFIG
from .framebuffer import Framebuffer, H, W
from .image import blit

# 缓动函数族：u ∈ [0,1]
_EASERS = {
    "LINEAR": lambda u: u,
    "QUINTIC_IN": lambda u: u ** 5,
    "QUINTIC_OUT": lambda u: 1.0 - (1.0 - u) ** 5,
}


def _ease(name: str, u: float) -> float:
    return _EASERS.get(name, lambda v: v)(u)


class SlidingDoor:
    """开关门状态机 + 渲染。progress: 0=全开，1=全关。"""

    OPEN = "OPEN"
    CLOSING = "CLOSING"
    CLOSED = "CLOSED"
    OPENING = "OPENING"

    def __init__(self, ctx) -> None:
        self._l = ctx.image(CONFIG.PATHS.DOOR_LEFT)
        self._r = ctx.image(CONFIG.PATHS.DOOR_RIGHT)
        self._state = self.OPEN
        self._start_ms = 0
        self._progress = 0.0

    # ---- 状态查询 ----

    @property
    def state(self) -> str:
        return self._state

    @property
    def is_open(self) -> bool:
        return self._state is self.OPEN and self._progress <= 0.0

    @property
    def is_closed(self) -> bool:
        return self._state is self.CLOSED and self._progress >= 1.0

    @property
    def animating(self) -> bool:
        return self._state in (self.CLOSING, self.OPENING)

    # ---- 控制 ----

    def close_now(self) -> None:
        """立即呈关闭状态（无动画），用于加载前盖上屏幕。"""
        self._state = self.CLOSED
        self._progress = 1.0

    def start_close(self, now_ms: int) -> None:
        """开始关门动画（快变慢）。"""
        self._state = self.CLOSING
        self._start_ms = now_ms
        self._progress = 0.0

    def start_open(self, now_ms: int) -> None:
        """开始开门动画（慢变快）。"""
        self._state = self.OPENING
        self._start_ms = now_ms
        self._progress = 1.0

    def update(self, now_ms: int) -> None:
        if not self.animating:
            return
        u = (now_ms - self._start_ms) / max(1, CONFIG.DOOR.DURATION_MS)
        if self._state is self.CLOSING:
            if u >= 1.0:
                self._state = self.CLOSED
                self._progress = 1.0
            else:
                self._progress = _ease(CONFIG.DOOR.EASING_CLOSE, u)
        else:  # OPENING
            if u >= 1.0:
                self._state = self.OPEN
                self._progress = 0.0
            else:
                self._progress = 1.0 - _ease(CONFIG.DOOR.EASING_OPEN, u)

    # ---- 渲染 ----

    def render(self, fb: Framebuffer) -> None:
        if self._progress <= 0.0:
            return
        # progress=1（全关）时偏移 0；progress=0（全开）时偏移最大
        dx_l = CONFIG.DOOR.OPEN_OFFSET_L_PX * (1.0 - self._progress)
        dx_r = CONFIG.DOOR.OPEN_OFFSET_R_PX * (1.0 - self._progress)
        if self._l is not None:
            # L 左下角在屏幕左下角 (1,1)；向左移出
            blit(fb, self._l, 1 - round(dx_l), 1)
        if self._r is not None:
            # R 右上角在屏幕右上角 (W,H)；向右移出
            blit(fb, self._r, W - self._r.width + 1 + round(dx_r), H - self._r.height + 1)
