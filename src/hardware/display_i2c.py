"""I2C 显示系统：只负责把最新 framebuffer 写到屏幕。

控制器型号/初始化序列做成可配置驱动（SSD1306 / SH1106）。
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
    """真实 I2C 屏幕（SSD1306 / SH1106 128x64）。"""

    def __init__(self) -> None:
        self.address = CONFIG.HARDWARE.DISPLAY_I2C_ADDRESS or 0x3C
        self.controller = CONFIG.HARDWARE.DISPLAY_CONTROLLER or "SSD1306"
        self._bus = None

    def init(self) -> None:
        try:
            from smbus2 import SMBus
        except ImportError as exc:
            raise RuntimeError("smbus2 不可用：pip install smbus2") from exc
        self._bus = SMBus(CONFIG.HARDWARE.DISPLAY_I2C_BUS)

        if self.controller == "SSD1306":
            self._init_ssd1306()
        else:
            self._init_sh1106()

    def _cmd(self, *values: int) -> None:
        for v in values:
            self._bus.write_byte_data(self.address, 0x00, v)

    def _init_ssd1306(self) -> None:
        self._cmd(
            0xAE,        # display off
            0xD5, 0x80,  # clock div
            0xA8, 0x3F,  # multiplex 64
            0xD3, 0x00,  # display offset 0
            0x40,        # start line 0
            0x8D, 0x14,  # charge pump on
            0x20, 0x00,  # memory mode horizontal
            0xA1,        # segment remap
            0xC8,        # COM scan dir
            0xDA, 0x12,  # COM pins
            0x81, 0xCF,  # contrast
            0xD9, 0xF1,  # precharge
            0xDB, 0x40,  # VCOM detect
            0xA4,        # resume display
            0xA6,        # normal (not inverted)
            0xAF,        # display on
        )

    def _init_sh1106(self) -> None:
        self._cmd(
            0xAE,
            0xD5, 0x80,
            0xA8, 0x3F,
            0xD3, 0x00,
            0x40,
            0xAD, 0x8B,  # SH1106 charge pump
            0x33, 0x01,  # SH1106 voltage
            0x20, 0x00,
            0xA1,
            0xC8,
            0xDA, 0x12,
            0x81, 0xCF,
            0xD9, 0xF1,
            0xDB, 0x40,
            0xA4,
            0xA6,
            0xAF,
        )

    def write(self, fb: Framebuffer) -> None:
        if self._bus is None:
            self.init()
        col_offset = 2 if self.controller != "SSD1306" else 0
        # framebuffer 是横向位图（每行 16 字节，每字节 8 个水平像素）；
        # SSD1306/SH1106 内存是纵向页（每页 8 行 × 128 列，每字节 = 某列的 8 个垂直像素）。
        # 因此必须逐页转置：page p 的第 col 字节，bit0~7 = 行 p*8+0 ~ p*8+7。
        for page in range(8):
            self._cmd(0xB0 + page, 0x00 + (col_offset & 0x0F), 0x10 + (col_offset >> 4))
            chunk = bytearray(128)
            for col in range(128):
                byte = 0
                for row in range(8):
                    fy = page * 8 + row
                    if fb.get_pixel_fb(col, fy):
                        byte |= 1 << row
                chunk[col] = byte
            # SMBus 单次最多 32 字节，分 4 块
            for i in range(0, 128, 32):
                self._bus.write_i2c_block_data(self.address, 0x40, list(chunk[i:i + 32]))

    def close(self) -> None:
        if self._bus is not None:
            try:
                self._bus.close()
            except Exception:  # noqa: BLE001
                pass
            self._bus = None
