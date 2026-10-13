"""FPGA SPI 协议（唯一协议定义源）。encode/decode + CRC16 + sequence。

Packet 格式（见 docs/SPI_PROTOCOL.md）：
  MAGIC(2) VERSION(1) TYPE(1) FLAGS(1) LENGTH(2 LE) SEQUENCE(4 LE) PAYLOAD CRC16(2 LE)
  CRC 范围：VERSION .. PAYLOAD 末尾；MAGIC 不纳入。
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Tuple

MAGIC = b"\x52\x50"
VERSION = 1

# 命令类型
PING = 0x01
PONG = 0x02
SYNC_REQ = 0x03
SYNC_RESP = 0x04
RESET = 0x05
PREPARE_GAME = 0x06
START_GAME = 0x07
PAUSE_GAME = 0x08
RESUME_GAME = 0x09
STOP_GAME = 0x0A
AUDIO_NOTE = 0x0B
AUDIO_CLEAR = 0x0C
AUDIO_STATUS_REQ = 0x0D
AUDIO_STATUS = 0x0E
TIME_REQ = 0x0F
TIME_STATUS = 0x10
INPUT_EVENT = 0x11
STATUS = 0x12

HEADER_SIZE = 13


class ProtocolError(Exception):
    pass


def crc16_ccitt_false(data: bytes) -> int:
    """CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF, no refin/refout, xorout 0。"""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def encode_packet(pkt_type: int, flags: int, sequence: int, payload: bytes) -> bytes:
    header = (
        MAGIC
        + bytes([VERSION, pkt_type, flags])
        + struct.pack("<H", len(payload))
        + struct.pack("<I", sequence)
    )
    crc = crc16_ccitt_false(bytes([VERSION, pkt_type, flags]) + struct.pack("<H", len(payload)) + struct.pack("<I", sequence) + payload)
    return header + payload + struct.pack("<H", crc)


@dataclass(frozen=True)
class Packet:
    pkt_type: int
    flags: int
    sequence: int
    payload: bytes


def decode_packet(data: bytes) -> Packet:
    if len(data) < HEADER_SIZE + 2:
        raise ProtocolError("packet too short")
    if data[0:2] != MAGIC:
        raise ProtocolError("bad magic")
    if data[2] != VERSION:
        raise ProtocolError("bad version")
    pkt_type = data[3]
    flags = data[4]
    length = struct.unpack("<H", data[5:7])[0]
    sequence = struct.unpack("<I", data[7:11])[0]
    if len(data) != HEADER_SIZE + length:
        raise ProtocolError("bad length")
    payload = data[11:11 + length]
    crc_field = struct.unpack("<H", data[11 + length:13 + length])[0]
    crc = crc16_ccitt_false(data[2:11 + length])
    if crc != crc_field:
        raise ProtocolError("crc mismatch")
    return Packet(pkt_type=pkt_type, flags=flags, sequence=sequence, payload=payload)


# ---- Payload 编解码 ----

def encode_audio_note(target_tick: int, voice_id: int, midi_note: int, duration_tick: int) -> bytes:
    return struct.pack("<IBBI", target_tick, voice_id, midi_note, duration_tick)


def decode_audio_note(payload: bytes) -> Tuple[int, int, int, int]:
    return struct.unpack("<IBBI", payload)


def encode_input_event(key_id: int, event_type: int, game_tick: int, system_tick: int, sequence: int) -> bytes:
    return struct.pack("<BBIII", key_id, event_type, game_tick, system_tick, sequence)


def decode_input_event(payload: bytes) -> Tuple[int, int, int, int, int]:
    return struct.unpack("<BBIII", payload)
