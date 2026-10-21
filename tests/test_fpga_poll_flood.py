"""poll() 回归：事件堆积/流行为下的 TIME_STATUS 获取。

模拟旧 spi_slave 从机行为：
- 读取事务长度 8 的倍数时字节流无损；diag 0xAA 表示 tx_fifo 空。
- 命令事务（13 字节）会从 tx_fifo 吃掉 2 字节（pop 后截断）。
新 poll 策略：先读空 fifo（全 0xAA），再发 TIME_REQ，再读 8 倍数。
"""
import struct

from hardware.fpga_link import SpiFpgaLink
from hardware.fpga_protocol import INPUT_EVENT, TIME_STATUS, encode_input_event, encode_packet


def _input_packet(key_id, ev_type, g_tick, seq) -> bytes:
    return encode_packet(INPUT_EVENT, 0, seq,
                         encode_input_event(key_id, ev_type, g_tick, 0, seq))


def _status_packet(game_tick, system_tick) -> bytes:
    return encode_packet(TIME_STATUS, 0, 99, struct.pack("<II", game_tick, system_tick))


def _make_link(initial_stream: bytes, game_tick: int, system_tick: int) -> SpiFpgaLink:
    link = SpiFpgaLink.__new__(SpiFpgaLink)  # 跳过 __init__
    link._seq = 0
    link._rx = b""
    link._last_game_tick = 0
    link._last_system_tick = 0
    out = bytearray(initial_stream)
    state = {"game": game_tick, "sys": system_tick}

    def fake_xfer(data: bytes) -> bytes:
        if len(data) >= 4 and data[3] == 0x0F:  # TIME_REQ 命令事务
            # 旧从机：命令事务从 tx_fifo 吃掉 2 字节（若有未读数据则被破坏）
            if out:
                del out[:min(2, len(out))]
            # 事务结束后 builder 生成 TIME_STATUS
            out.extend(_status_packet(state["game"], state["sys"]))
            n = len(data)
            chunk = bytes(out[:n])
            del out[:n]
            return chunk
        # 读取事务：按 fifo 内容 + 0xAA diag 填充
        n = len(data)
        chunk = bytearray()
        for _ in range(n):
            chunk.append(out.pop(0) if out else 0xAA)
        return bytes(chunk)

    link._xfer = fake_xfer
    return link


def test_poll_survives_four_key_flood():
    """8 个 INPUT_EVENT 堆积，poll 读空后拿到 TIME_STATUS。"""
    stream = b""
    for i in range(8):
        stream += _input_packet(i % 4 + 1, 1, 123400 + i, i + 1)
    link = _make_link(stream, 999999, 888888)

    events, status = link.poll()
    assert len(events) == 8
    assert [e.key.value for e in events] == [1, 2, 3, 4, 1, 2, 3, 4]
    assert status.game_tick == 999999
    assert status.system_tick == 888888


def test_poll_single_status_only():
    """fifo 空：直接拿到 TIME_STATUS。"""
    link = _make_link(b"", 555, 444)
    events, status = link.poll()
    assert events == []
    assert status.game_tick == 555
    assert status.system_tick == 444


def test_poll_huge_flood_many_packets():
    """20 个输入包堆积，仍全部读出 + 状态正确。"""
    stream = b""
    for i in range(20):
        stream += _input_packet(i % 5 + 1, 1, 7000 + i, i + 1)
    link = _make_link(stream, 777777, 666666)

    events, status = link.poll()
    assert len(events) == 20
    assert status.game_tick == 777777
    assert status.system_tick == 666666


def test_poll_consecutive_polls_stable():
    """连续 poll：状态不回退为 0，后续帧正常。"""
    stream = b""
    for i in range(6):
        stream += _input_packet(i % 3 + 1, 1, 50000 + i, i + 1)
    link = _make_link(stream, 424242, 313131)

    results = [link.poll() for _ in range(5)]
    assert results[0][1].game_tick == 424242
    for events, status in results[1:]:
        assert status.game_tick == 424242  # 后续帧不回退为 0


def test_poll_fallback_no_zero_when_status_lost():
    """若 TIME_STATUS 未拿到，回退上次成功值，绝不返回 0。"""
    link = _make_link(b"", 12345, 67890)
    _, status = link.poll()
    assert status.game_tick == 12345
    # 破坏状态生成（后续 poll 拿不到新状态）仍不回退
    link._xfer = lambda data: bytes([0xAA] * len(data))  # fifo 永远空、无响应
    _, status2 = link.poll()
    assert status2.game_tick == 12345  # 回退上次成功值
    assert status2.system_tick == 67890
