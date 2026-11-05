"""I2C 显示系统：只负责把最新 framebuffer 写到屏幕。

控制器型号/初始化序列做成可配置驱动（SSD1306 / SH1106）。
"""
from __future__ import annotations

import time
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
        self._last_frame = None   # 上一帧字节，用于只刷新变化页

    def init(self) -> None:
        try:
            from smbus2 import SMBus
        except ImportError as exc:
            raise RuntimeError("smbus2 不可用：pip install smbus2") from exc
        self._bus = SMBus(CONFIG.HARDWARE.DISPLAY_I2C_BUS)
        self._last_frame = None   # 屏幕内容未知 -> 首帧全刷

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
        """只刷新内容发生变化的页（I2C 全帧 1KB 在 400kHz 下要 ~31ms，是全流程最大开销）。

        总线可能偶发 NACK（Errno 121，线与蜂鸣器/FPGA 共用电源时电压波动会触发）。
        这里做一次重试，再失败则重置总线并让下一帧全刷，绝不把异常抛给主循环。
        """
        data = fb.to_bytes()
        if self._last_frame is None:
            pages = range(8)
        else:
            pages = [p for p in range(8)
                     if data[p * 128:(p + 1) * 128] != self._last_frame[p * 128:(p + 1) * 128]]
            if not pages:
                return
        try:
            self.write_pages(fb, pages, data=data)
        except OSError:
            # 瞬态总线错误：稍等重试一次
            time.sleep(0.002)
            try:
                if self._bus is None:
                    self.init()
                self.write_pages(fb, pages, data=data)
            except OSError:
                # 仍然失败：重置总线，并强制下一帧全刷以恢复一致画面
                self._recover_bus()
                return
        self._last_frame = data

    def _recover_bus(self) -> None:
        try:
            if self._bus is not None:
                self._bus.close()
        except Exception:  # noqa: BLE001
            pass
        self._bus = None
        self._last_frame = None      # 下次写入全帧刷新

    def write_pages(self, fb: Framebuffer, pages, data: bytes = None) -> None:
        """只刷新指定页（局部更新，用于闪烁等高频局部刷新）。"""
        if self._bus is None:
            self.init()
        col_offset = 2 if self.controller != "SSD1306" else 0
        # framebuffer 是横向位图（每行 16 字节，每字节 8 个水平像素，bit7 最左）；
        # SSD1306/SH1106 内存是纵向页（每页 8 行 × 128 列，每字节 = 某列的 8 个垂直像素）。
        # 逐页转置：直接用字节缓冲，避免逐像素 get_pixel_fb 的函数调用开销。
        from smbus2 import i2c_msg

        if data is None:
            data = fb.to_bytes()  # 1024 字节，行优先，每行 16 字节
        msgs = []
        for page in pages:
            base = page * 128  # 该页 8 行 × 16 字节的起始
            chunk = bytearray(128)
            for col in range(128):
                byte_idx = col >> 3
                bit = 7 - (col & 7)
                mask = 1 << bit
                v = 0
                for r in range(8):
                    if data[base + r * 16 + byte_idx] & mask:
                        v |= 1 << r
                chunk[col] = v
            # SSD1306 I2C 协议：每个 message 首字节是控制字节（0x00=命令流，0x40=数据流）
            msgs.append(i2c_msg.write(
                self.address,
                [0x00, 0xB0 + page, 0x00 + (col_offset & 0x0F), 0x10 + (col_offset >> 4)],
            ))
            msgs.append(i2c_msg.write(self.address, [0x40] + list(chunk)))
        self._bus.i2c_rdwr(*msgs)

    def close(self) -> None:
        if self._bus is not None:
            try:
                self._bus.close()
            except Exception:  # noqa: BLE001
                pass
            self._bus = None
