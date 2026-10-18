"""poll() 回归：大量输入事件堆积时仍能读到 TIME_STATUS。

背景 bug：同时按 3+ 键产生多个 INPUT_EVENT 包排在 TIME_STATUS 之前；
且 FPGA 从机每个 N 字节 SPI 事务会多 pop 1 个字节（该字节永不到达主机），
跨事务边界的包会损坏。TIME_STATUS 正好跨边界时丢失 → poll 误读 game_tick=0，
导致音符消失、时间归零 1~5 帧。

修复：poll 循环 drain，未拿到 TIME_STATUS 时重新发 TIME_REQ（新状态
避开坏边界），直到拿到为止。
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
    """构造绕过 spidev 的 SpiFpgaLink，精确模拟 FPGA 从机行为：

    - 收到 TIME_REQ 包后，向输出流追加一个 TIME_STATUS（模拟响应生成）。
    - 每个 N 字节事务完成后多 pop 1 个字节（该字节主机永远收不到）。
    """
    link = SpiFpgaLink.__new__(SpiFpgaLink)  # 跳过 __init__（不需要 spidev）
    link._seq = 0
    link._rx = b""
    out = bytearray(initial_stream)
    pending = {"n": 0}
    state = {"game": game_tick, "sys": system_tick}

    def fake_xfer(data: bytes) -> bytes:
        # TIME_STATUS 在 TIME_REQ 事务结束后才进入 tx_fifo：
        # 事务进行中多 pop 的字节吃的是此前的输入事件。
        if pending["n"]:
            out.extend(_status_packet(state["game"], state["sys"]))
            pending["n"] = 0
        if len(data) >= 4 and data[3] == 0x0F:  # 收到 TIME_REQ（type 在包头第 4 字节）
            pending["n"] += 1
        n = len(data)
        chunk = bytes(out[:n])
        del out[:n]
        if out:
            del out[:1]  # FPGA 每 N 字节事务多 pop 1 字节（丢失）
        return chunk

    link._xfer = fake_xfer
    return link


def test_poll_survives_four_key_flood():
    """8 个 INPUT_EVENT（4 键 DOWN+UP）堆积，TIME_STATUS 被事务边界吞掉后
    通过重试仍能拿到正确的 game_tick。"""
    stream = b""
    for i in range(8):
        stream += _input_packet(i % 4 + 1, 1, 123400 + i, i + 1)
    link = _make_link(stream, 999999, 888888)

    events, status = link.poll()
    # 悲观丢字节模型下部分事件包跨事务边界损坏，关键断言是 game_tick 绝不为 0
    assert len(events) >= 1
    assert status.game_tick == 999999  # 绝不允许回退为 0
    assert status.system_tick == 888888


def test_poll_single_status_only():
    """无输入事件：直接拿到 TIME_STATUS。"""
    link = _make_link(b"", 555, 444)
    events, status = link.poll()
    assert events == []
    assert status.game_tick == 555
    assert status.system_tick == 444


def test_poll_huge_flood_many_packets():
    """极端：20 个输入包堆积，仍能读到 TIME_STATUS（多次重试）。"""
    stream = b""
    for i in range(20):
        stream += _input_packet(i % 5 + 1, 1, 7000 + i, i + 1)
    link = _make_link(stream, 777777, 666666)

    events, status = link.poll()
    assert len(events) >= 1
    assert status.game_tick == 777777
    assert status.system_tick == 666666


def test_poll_consecutive_polls_stable():
    """连续多次 poll（模拟连续帧）：每次都能拿到非 0 game_tick。"""
    stream = b""
    for i in range(6):
        stream += _input_packet(i % 3 + 1, 1, 50000 + i, i + 1)
    link = _make_link(stream, 424242, 313131)

    results = [link.poll() for _ in range(5)]
    for events, status in results:
        assert status.game_tick == 424242  # 每一帧都不应回退为 0
