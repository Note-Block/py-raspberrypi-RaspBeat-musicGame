"""统一 Marquee：静止 1s -> 每 500ms 左移一个字符 -> 循环。

基于外部单调时间（ms）计算滚动位置，不使用 render FPS 计数。
文本长度不超过槽位时不滚动。
"""
from __future__ import annotations

from config import CONFIG


class Marquee:
    def __init__(
        self,
        text: str,
        slot_chars: int,
        idle_ms: int = None,
        step_ms: int = None,
    ) -> None:
        self.text = text
        self.slot_chars = slot_chars
        self.idle_ms = idle_ms if idle_ms is not None else CONFIG.TIMING.MARQUEE_IDLE_MS
        self.step_ms = step_ms if step_ms is not None else CONFIG.TIMING.MARQUEE_STEP_MS

    @property
    def scrolls(self) -> bool:
        return len(self.text) > self.slot_chars

    def offset(self, elapsed_ms: int) -> int:
        """返回当前应左移的字符数（0 = 未滚动）。"""
        if not self.scrolls:
            return 0
        if elapsed_ms < self.idle_ms:
            return 0
        # 完整循环：静止 idle -> 滚出 len*step -> 回到起点再静止 idle
        n = len(self.text)
        period = self.idle_ms + n * self.step_ms + self.idle_ms
        t = elapsed_ms % period
        if t < self.idle_ms:
            return 0
        scroll_t = t - self.idle_ms
        if scroll_t >= n * self.step_ms:
            return 0
        return scroll_t // self.step_ms + 1

    def visible(self, elapsed_ms: int) -> str:
        off = self.offset(elapsed_ms)
        if not self.scrolls:
            return self.text[:self.slot_chars]
        # 补空格到槽位宽度：文字向左滚动时窗口宽度固定，最后阶段右端为空白
        # （文字尾部逐个从左端移出，直到“全部离开显示区域”）
        return self.text[off:off + self.slot_chars].ljust(self.slot_chars)
