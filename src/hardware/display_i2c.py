"""I2C 显示系统：只负责把最新 framebuffer 写到屏幕。

屏幕 I2C 地址/控制器型号在 config 中配置；启动自检时探测，多候选地址必须报错。
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from config import CONFIG
from render.framebuffer import Framebuffer


class Display(ABC):
    @abstractmethod
    def init(self) -> None:
        ...

    @abstractmethod
    def write(self, fb: Framebuffer) -> None:
        ...

    @abstractmethod
    def close(self) -> None:
        ...


class FakeDisplay(Display):
    """无屏幕测试用：记录写入帧数。"""

    def __init__(self) -> None:
        self.frames = 0
        self.last_frame: bytes = b""

    def init(self) -> None:
        pass

    def write(self, fb: Framebuffer) -> None:
        self.frames += 1
        self.last_frame = fb.to_bytes()

    def close(self) -> None:
        pass


class I2cDisplay(Display):
    """真实 I2C 屏幕（SSD1306/SH1106 等）。仅在 Raspberry Pi 上可用。

    具体控制器型号/初始化命令未定，做成可配置驱动；实板联调时补齐。
    """

    def __init__(self) -> None:
        if CONFIG.HARDWARE.DISPLAY_I2C_ADDRESS is None:
            raise RuntimeError("DISPLAY_I2C_ADDRESS 未配置：请先探测屏幕地址")
        self.address = CONFIG.HARDWARE.DISPLAY_I2C_ADDRESS
        self._bus = None

    def init(self) -> None:
        try:
            from smbus2 import SMBus
        except ImportError as exc:
            raise RuntimeError("smbus2 不可用：I2cDisplay 仅在 Raspberry Pi 上使用") from exc
        self._bus = SMBus(CONFIG.HARDWARE.DISPLAY_I2C_BUS)
        # 初始化命令序列按实际控制器配置（实板联调时补齐）

    def write(self, fb: Framebuffer) -> None:
        if self._bus is None:
            self.init()
        # 实板联调时实现：写 framebuffer 1024 bytes 到屏幕显存

    def close(self) -> None:
        if self._bus is not None:
            self._bus.close()
            self._bus = None
