"""SPI 原始通信调试：发 PING 包，打印返回字节。在树莓派上运行。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import spidev
from hardware.fpga_protocol import PING, decode_packet, encode_packet, ProtocolError

spi = spidev.SpiDev()
spi.open(0, 0)
spi.max_speed_hz = 2000000
spi.mode = 0

pkt = encode_packet(PING, 0, 1, b"")
print("PING pkt (%d bytes):" % len(pkt), pkt.hex())

# 发 3 次 PING
for i in range(3):
    resp = bytes(spi.xfer2(list(pkt)))
    print(f"tx[{i}] resp:", resp.hex())
    time.sleep(0.02)

# 连续 drain，看返回包
buf = b""
for i in range(5):
    resp = bytes(spi.xfer2([0] * 20))
    buf += resp
    time.sleep(0.02)
print("drain raw:", buf.hex())

# 尝试解析
while True:
    idx = buf.find(b"\x52\x50")
    if idx < 0:
        break
    buf = buf[idx:]
    if len(buf) < 13:
        break
    import struct
    length = struct.unpack("<H", buf[5:7])[0]
    total = 13 + length
    if len(buf) < total:
        break
    raw = buf[:total]
    buf = buf[total:]
    try:
        p = decode_packet(raw)
        print("decoded pkt type=0x%02X seq=%d payload=%s" % (p.pkt_type, p.sequence, p.payload.hex()))
    except ProtocolError as e:
        print("decode error:", e, raw.hex())

spi.close()
