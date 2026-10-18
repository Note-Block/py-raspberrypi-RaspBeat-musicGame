"""FPGA 通信层。

- FpgaLink：抽象接口（SPI 唯一 owner；其他线程通过队列提交命令）。
- FakeFpgaLink：模拟 FPGA，供无硬件测试与开发。
- SpiFpgaLink：真实 SPI（仅在 Raspberry Pi 上可用）。
"""
from __future__ import annotations

import struct
import time
from abc import ABC, abstractmethod
from typing import List, Optional

from config import CONFIG
from content.models import AudioEvent, InputEvent, InputType, Key
from .fpga_events import FpgaStatus
from .fpga_protocol import (
    AUDIO_CLEAR, AUDIO_NOTE, INPUT_EVENT, PAUSE_GAME, PING, PONG, PREPARE_GAME,
    RESET, RESUME_GAME, START_GAME, STOP_GAME, SYNC_REQ, TIME_REQ, TIME_STATUS,
    ProtocolError, decode_input_event, decode_packet, encode_audio_note,
    encode_packet,
)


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
    """真实 SPI 链接（Raspberry Pi SPI0，FPGA 从机）。"""

    MAGIC = b"\x52\x50"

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
        self._spi.bits_per_word = 8
        self._seq = 0
        self._rx = b""  # 累积的接收字节流（FPGA 返回包）

    # ---- 底层 ----

    def _next_seq(self) -> int:
        self._seq = (self._seq + 1) & 0xFFFFFFFF
        return self._seq

    def _xfer(self, data: bytes) -> bytes:
        return bytes(self._spi.xfer2(list(data)))

    def _send_packet(self, pkt_type: int, payload: bytes = b"") -> None:
        pkt = encode_packet(pkt_type, 0, self._next_seq(), payload)
        self._rx += self._xfer(pkt)

    def _extract_packets(self):
        """从接收缓冲中提取完整返回包。

        FPGA 从机每个 N 字节事务会多 pop 1 个字节，跨事务边界的包因此损坏；
        损坏包的长度字段可能是垃圾值（巨大），若等待其"完整"会永久卡住。
        因此：长度字段异常（>64）视为假 MAGIC，跳过 1 字节继续扫描；
        CRC 失败的完整包直接丢弃并继续。
        """
        packets = []
        while True:
            idx = self._rx.find(self.MAGIC)
            if idx < 0:
                break
            if idx > 0:
                self._rx = self._rx[idx:]
            if len(self._rx) < 13:
                break
            length = struct.unpack("<H", self._rx[5:7])[0]
            if length > 64:
                # 假 MAGIC（流被丢字节破坏）：当前所有返回包 payload <= 14，
                # 异常长度跳过 1 字节重新扫描
                self._rx = self._rx[1:]
                continue
            total = 13 + length
            if len(self._rx) < total:
                break
            raw = self._rx[:total]
            self._rx = self._rx[total:]
            try:
                packets.append(decode_packet(raw))
            except ProtocolError:
                pass
        return packets

    def _drain(self, n: int = 1):
        """发 n 个空字节，收集并返回解析出的包。"""
        self._rx += self._xfer(b"\x00" * n)
        return self._extract_packets()

    def _wait_response(self, expected_type: int, timeout_ms: int = 20):
        """等待并读取指定类型的响应包（先等响应生成，再一次 drain 多字节）。"""
        time.sleep(0.0001)  # 等待 FPGA 响应生成（延迟约 20us）
        deadline = time.time() + timeout_ms / 1000.0
        while time.time() < deadline:
            for p in self._drain(32):
                if p.pkt_type == expected_type:
                    return p
            time.sleep(0.0001)
        return None

    # ---- FpgaLink 接口 ----

    def ping(self) -> bool:
        # 上电/固化重启后首次通信可能有瞬态（cs 同步器建立、SPI 时钟稳定等），
        # 失败时短暂等待后重试，最多 3 次。
        for _ in range(3):
            self._send_packet(PING)
            if self._wait_response(PONG) is not None:
                return True
            time.sleep(0.02)
        return False

    def sync_time(self) -> int:
        """返回 FPGA System Time（tick）。"""
        self._send_packet(SYNC_REQ)
        p = self._wait_response(TIME_STATUS)
        if p is None:
            return 0
        game_tick, system_tick = struct.unpack("<II", p.payload)
        return system_tick

    def reset(self) -> None:
        self._send_packet(RESET)

    def prepare_game(self) -> None:
        self._send_packet(PREPARE_GAME)

    def start_game(self) -> None:
        self._send_packet(START_GAME)

    def pause_game(self) -> None:
        self._send_packet(PAUSE_GAME)

    def resume_game(self) -> None:
        self._send_packet(RESUME_GAME)

    def stop_game(self) -> None:
        self._send_packet(STOP_GAME)

    def send_audio_events(self, events: List[AudioEvent]) -> None:
        for e in events:
            self._send_packet(
                AUDIO_NOTE,
                encode_audio_note(e.target_time, e.voice_id, e.midi_note, e.duration),
            )

    def clear_audio(self) -> None:
        self._send_packet(AUDIO_CLEAR)

    def poll(self):
        """读输入事件 + 时间状态。

        SPI 全双工 quirk：FPGA 每 N 字节事务 pop N+1 字节（多 pop 1 字节未读），
        因此必须先 drain 读出已生成的输入事件（单次大事务，包完整），
        再发 TIME_REQ 请求时间状态——否则 TIME_REQ 的 13 字节事务会截断
        INPUT_EVENT 包中间，导致丢字节、包损坏。

        同时按多个键会产生多个 INPUT_EVENT 包堆积在 tx_fifo 中，排在 TIME_STATUS
        之前；必须循环 drain 直到读全 TIME_STATUS（带截止时间兜底），
        否则该次 poll 的 game_tick 会误读为 0，导致音符瞬间消失、时间归零。
        """
        # 1) 先读已生成的输入事件（单次大事务，保证每个包完整）
        packets = self._drain(64)
        # 2) 请求时间状态。
        #    FPGA 从机特性：每个 N 字节 SPI 事务会多 pop 1 个字节（该字节永远不会
        #    发到主机），跨事务边界的包会因此损坏。TIME_STATUS 若正好跨边界就丢了；
        #    所以循环 drain，未拿到 TIME_STATUS 时重新请求（新状态位置不同，
        #    通常能避开边界），直到拿到为止（截止时间兜底）。
        self._send_packet(TIME_REQ)
        deadline = time.time() + 0.02  # 20ms 上限兜底
        status_pkt = None
        retries = 0
        while True:
            new_packets = self._drain(32)
            packets += new_packets
            for p in new_packets:
                if p.pkt_type == TIME_STATUS:
                    status_pkt = p  # 取最后一个（最新）
            if status_pkt is not None or time.time() >= deadline:
                break
            if retries < 8:
                self._send_packet(TIME_REQ)  # 重新请求新 TIME_STATUS
                retries += 1
            time.sleep(0.0001)  # 等待 FPGA 响应生成（约 20us）
        if status_pkt is None:
            # 兜底：没拿到新状态时，使用本次累积中最新的 TIME_STATUS（绝不返回 0）
            for p in reversed(packets):
                if p.pkt_type == TIME_STATUS:
                    status_pkt = p
                    break
        events = []
        game_tick = 0
        system_tick = 0
        for p in packets:
            if p.pkt_type == INPUT_EVENT:
                key_id, ev_type, g_tick, s_tick, seq = decode_input_event(p.payload)
                events.append(InputEvent(
                    key=Key(key_id), type=InputType(ev_type), game_tick=g_tick,
                    sequence=seq, system_tick=s_tick,
                ))
        if status_pkt is not None:
            game_tick, system_tick = struct.unpack("<II", status_pkt.payload)
        status = FpgaStatus(game_tick=game_tick, system_tick=system_tick)
        return events, status

    def close(self) -> None:
        try:
            self._spi.close()
        except Exception:  # noqa: BLE001
            pass
