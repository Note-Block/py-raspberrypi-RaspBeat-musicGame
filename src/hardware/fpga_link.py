"""FPGA 通信层。

- FpgaLink：抽象接口（SPI 唯一 owner；其他线程通过队列提交命令）。
- FakeFpgaLink：模拟 FPGA，供无硬件测试与开发。
- SpiFpgaLink：真实 SPI（仅在 Raspberry Pi 上可用）。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Optional

from config import CONFIG
from content.models import AudioEvent, InputEvent
from .fpga_events import FpgaStatus


class FpgaLink(ABC):
    """FPGA 通信接口。"""

    @abstractmethod
    def ping(self) -> bool:
        ...

    @abstractmethod
    def sync_time(self) -> int:
        """返回 FPGA System Time（tick）。"""
        ...

    @abstractmethod
    def reset(self) -> None:
        ...

    @abstractmethod
    def prepare_game(self) -> None:
        ...

    @abstractmethod
    def start_game(self) -> None:
        ...

    @abstractmethod
    def pause_game(self) -> None:
        ...

    @abstractmethod
    def resume_game(self) -> None:
        ...

    @abstractmethod
    def stop_game(self) -> None:
        ...

    @abstractmethod
    def send_audio_events(self, events: List[AudioEvent]) -> None:
        ...

    @abstractmethod
    def clear_audio(self) -> None:
        ...

    @abstractmethod
    def poll(self) -> tuple[List[InputEvent], FpgaStatus]:
        """读取输入事件 + 状态。"""
        ...

    @abstractmethod
    def close(self) -> None:
        ...


class FakeFpgaLink(FpgaLink):
    """模拟 FPGA：由外部推进时间，可注入输入事件。"""

    def __init__(self) -> None:
        self.system_tick = 0
        self.game_tick = 0
        self._running = False
        self._input_queue: List[InputEvent] = []
        self._audio_horizon = 0
        self._audio_depth = 0
        self._audio_sent: List[AudioEvent] = []
        self._seq = 0

    # ---- 测试/模拟辅助 ----

    def advance(self, dt_ms: int) -> None:
        dt_tick = int(round(dt_ms * CONFIG.TIMING.TICKS_PER_SEC / 1000.0))
        self.system_tick += dt_tick
        if self._running:
            self.game_tick += dt_tick

    def inject_input(self, key, input_type, game_tick: Optional[int] = None) -> None:
        self._seq += 1
        self._input_queue.append(InputEvent(
            key=key, type=input_type,
            game_tick=game_tick if game_tick is not None else self.game_tick,
            sequence=self._seq, system_tick=self.system_tick,
        ))

    # ---- FpgaLink 接口 ----

    def ping(self) -> bool:
        return True

    def sync_time(self) -> int:
        return self.system_tick

    def reset(self) -> None:
        self._running = False
        self.game_tick = 0
        self._audio_horizon = 0
        self._audio_depth = 0
        self._audio_sent.clear()

    def prepare_game(self) -> None:
        self.reset()
        self._running = False

    def start_game(self) -> None:
        self.game_tick = 0
        self._running = True

    def pause_game(self) -> None:
        self._running = False

    def resume_game(self) -> None:
        self._running = True

    def stop_game(self) -> None:
        self._running = False

    def send_audio_events(self, events: List[AudioEvent]) -> None:
        for e in events:
            self._audio_sent.append(e)
            self._audio_horizon = max(self._audio_horizon, e.target_time + e.duration)
        self._audio_depth = len(self._audio_sent)

    def clear_audio(self) -> None:
        self._audio_horizon = 0
        self._audio_depth = 0
        self._audio_sent.clear()

    def poll(self) -> tuple[List[InputEvent], FpgaStatus]:
        events = list(self._input_queue)
        self._input_queue.clear()
        status = FpgaStatus(
            system_tick=self.system_tick,
            game_tick=self.game_tick,
            audio_horizon=self._audio_horizon,
            audio_depth=self._audio_depth,
        )
        return events, status

    def close(self) -> None:
        pass


class SpiFpgaLink(FpgaLink):
    """真实 SPI 链接（仅在 Raspberry Pi 上可用，import spidev）。"""

    def __init__(self) -> None:
        try:
            import spidev  # noqa: F401
        except ImportError as exc:
            raise RuntimeError("spidev 不可用：SpiFpgaLink 仅在 Raspberry Pi 上使用") from exc
        import spidev
        self._spi = spidev.SpiDev()
        self._spi.open(CONFIG.HARDWARE.SPI_BUS, CONFIG.HARDWARE.SPI_DEVICE)
        self._spi.max_speed_hz = CONFIG.HARDWARE.SPI_SPEED_HZ
        self._spi.mode = CONFIG.HARDWARE.SPI_MODE
        self._seq = 0

    def _transact(self, data: bytes) -> bytes:
        return bytes(self._spi.xfer2(list(data)))

    def ping(self) -> bool:
        from .fpga_protocol import PING, encode_packet
        self._seq += 1
        self._transact(encode_packet(PING, 0, self._seq, b""))
        return True

    def sync_time(self) -> int:
        raise NotImplementedError("SPI 实板协议在 Raspberry Pi 上联调时实现")

    def reset(self) -> None:
        pass

    def prepare_game(self) -> None:
        pass

    def start_game(self) -> None:
        pass

    def pause_game(self) -> None:
        pass

    def resume_game(self) -> None:
        pass

    def stop_game(self) -> None:
        pass

    def send_audio_events(self, events: List[AudioEvent]) -> None:
        pass

    def clear_audio(self) -> None:
        pass

    def poll(self) -> tuple[List[InputEvent], FpgaStatus]:
        return [], FpgaStatus()

    def close(self) -> None:
        self._spi.close()
