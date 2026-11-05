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
        self._last_game_tick = 0    # 上次成功读到的 game_tick（兜底不回退）
        self._last_system_tick = 0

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

    def _drain_until_empty(self, timeout_ms: float = 8.0):
        """把 tx_fifo 读空（读到全 0xAA = diag 填充表示空），返回解析到的包。"""
        out = []
        deadline = time.time() + timeout_ms / 1000.0
        while True:
            data = self._xfer(b"\x00" * 64)   # 64 = 8 的倍数
            self._rx += data
            out += self._extract_packets()
            if all(b == 0xAA for b in data):
                return out
            if time.time() > deadline:
                return out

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

        关键约束（旧 spi_slave 行为）：
        - 读取事务长度必须是 8 的倍数，否则事务边界丢 bit、返回包损坏。
        - 发送命令（13 字节事务）会从 tx_fifo pop 2 字节；若 fifo 中还有未读
          响应，流会被破坏。因此发送 TIME_REQ 前必须把 tx_fifo 读空
          （读到全 0xAA = diag 填充字节，表示 fifo 空）。
        - 拿不到新状态时返回上次成功值（绝不回退为 0），避免显示闪断。

        时延控制：单次 TIME_REQ 偶尔拿不到响应（FPGA 侧响应窗口恰好被 builder
        占用，实测约 8%）。旧实现会死等 25ms，直接造成掉帧；现在最多重试 3 轮、
        每轮最多等 3ms（最坏 ~10ms），重试可自愈且不会长时间阻塞主循环。
        """
        packets = []
        status_pkt = None
        for _ in range(3):
            packets += self._drain_until_empty()   # 保持"命令前 fifo 必须为空"
            self._send_packet(TIME_REQ)
            time.sleep(0.0002)                     # 等待 FPGA 生成 TIME_STATUS
            t_end = time.time() + 0.003
            while time.time() < t_end:
                data = self._xfer(b"\x00" * 24)    # 24 = 8 的倍数
                self._rx += data
                for p in self._extract_packets():
                    packets.append(p)
                    if p.pkt_type == TIME_STATUS:
                        status_pkt = p
                if status_pkt is not None:
                    break
            if status_pkt is not None:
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
            self._last_game_tick = game_tick
            self._last_system_tick = system_tick
        else:
            # 兜底：用上次成功值，绝不让 game_tick 回退为 0
            game_tick = self._last_game_tick
            system_tick = self._last_system_tick
        status = FpgaStatus(game_tick=game_tick, system_tick=system_tick)
        return events, status

    def close(self) -> None:
        try:
            self._spi.close()
        except Exception:  # noqa: BLE001
            pass
