"""Milestone 08/09 测试：FPGA 协议 CRC/编解码 + 音频调度。"""
import pytest

from audio.audio_scheduler import AudioScheduler
from content.models import AudioEvent
from hardware.fpga_link import FakeFpgaLink
from hardware.fpga_protocol import (
    AUDIO_NOTE, ProtocolError, crc16_ccitt_false, decode_audio_note, decode_packet,
    encode_audio_note, encode_packet,
)


def test_crc16_check_value():
    assert crc16_ccitt_false(b"123456789") == 0x29B1


def test_crc16_empty():
    assert crc16_ccitt_false(b"") == 0xFFFF


def test_packet_roundtrip():
    pkt = encode_packet(AUDIO_NOTE, 0, 7, encode_audio_note(1000, 3, 72, 1800))
    decoded = decode_packet(pkt)
    assert decoded.pkt_type == AUDIO_NOTE
    assert decoded.sequence == 7
    assert decode_audio_note(decoded.payload) == (1000, 3, 72, 1800)


def test_packet_crc_detected():
    pkt = bytearray(encode_packet(AUDIO_NOTE, 0, 7, b"\x00"))
    pkt[-1] ^= 0xFF  # 破坏 CRC
    with pytest.raises(ProtocolError):
        decode_packet(bytes(pkt))


def test_packet_bad_magic():
    with pytest.raises(ProtocolError):
        decode_packet(b"\x00" * 20)


def test_audio_scheduler_lookahead():
    fpga = FakeFpgaLink()
    events = [AudioEvent(target_time=t * 10000, voice_id=i % 8, midi_note=60 + i,
                         duration=100, sequence=i) for i, t in enumerate(range(5))]
    sched = AudioScheduler(fpga, events)
    sched.reset()
    # 当前 0，horizon 0 < 15000 -> 补充到 30000，发送 target<=30000 的 4 个
    sched.update(0, fpga.poll()[1])
    assert len(fpga._audio_sent) == 4
    # 再次 update 不应重复发送
    sched.update(0, fpga.poll()[1])
    assert len(fpga._audio_sent) == 4
    # 时间推进到 20000 -> horizon(30100) < 20000+15000=35000 -> 补充
    fpga.advance(20000)
    fpga.game_tick = 20000
    sched.update(20000, fpga.poll()[1])
    assert len(fpga._audio_sent) == 5
