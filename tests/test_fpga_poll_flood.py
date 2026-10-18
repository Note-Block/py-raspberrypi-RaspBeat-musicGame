"""poll() 回归：大量输入事件堆积在 tx_fifo 时仍能读到 TIME_STATUS。

背景 bug：同时按 4 键产生多个 INPUT_EVENT 包排在 TIME_STATUS 之前，
旧实现只 drain 两次读不到 TIME_STATUS，game_tick 误读为 0，
导致音符瞬间消失、时间归零。
"""
import struct

from hardware.fpga_link import SpiFpgaLink
from hardware.fpga_protocol import INPUT_EVENT, TIME_STATUS, encode_input_event, encode_packet


def _make_link(stream: bytes) -> SpiFpgaLink:
    """构造一个绕过 spidev 的 SpiFpgaLink，_xfer 从预置字节流取数。"""
    link = SpiFpgaLink.__new__(SpiFpgaLink)  # 跳过 __init__（不需要 spidev）
    link._seq = 0
    link._rx = b""
    pos = {"i": 0}

    def fake_xfer(data: bytes) -> bytes:
        n = len(data)
        chunk = stream[pos["i"]:pos["i"] + n]
        pos["i"] += len(chunk)
        return bytes(chunk)

    link._xfer = fake_xfer
    return link


def _input_packet(key_id, ev_type, g_tick, seq) -> bytes:
    return encode_packet(INPUT_EVENT, 0, seq,
                         encode_input_event(key_id, ev_type, g_tick, 0, seq))


def _status_packet(game_tick, system_tick) -> bytes:
    return encode_packet(TIME_STATUS, 0, 99, struct.pack("<II", game_tick, system_tick))


def test_poll_survives_four_key_flood():
    """8 个 INPUT_EVENT（4 键 DOWN+UP）堆积，TIME_STATUS 排在最后。"""
    stream = b""
    for i in range(8):
        stream += _input_packet(i % 4 + 1, 1, 123400 + i, i + 1)
    stream += _status_packet(999999, 888888)

    link = _make_link(stream)
    events, status = link.poll()
    assert len(events) == 8
    assert [e.key.value for e in events] == [1, 2, 3, 4, 1, 2, 3, 4]
    assert status.game_tick == 999999
    assert status.system_tick == 888888


def test_poll_single_status_only():
    """无输入事件：TIME_STATUS 在第一笔 drain 就出现（旧状态兜底也正确）。"""
    link = _make_link(_status_packet(555, 444))
    events, status = link.poll()
    assert events == []
    assert status.game_tick == 555
    assert status.system_tick == 444


def test_poll_huge_flood_many_packets():
    """极端：20 个输入包堆积，仍能读到最后面的 TIME_STATUS。"""
    stream = b""
    for i in range(20):
        stream += _input_packet(i % 5 + 1, 1, 7000 + i, i + 1)
    stream += _status_packet(777777, 666666)

    link = _make_link(stream)
    events, status = link.poll()
    assert len(events) == 20
    assert status.game_tick == 777777
