"""低速 SPI 调试：不同速度下发 PING，观察返回。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import spidev
from hardware.fpga_protocol import PING, encode_packet

for speed in (100000, 500000, 1000000):
    spi = spidev.SpiDev()
    spi.open(0, 0)
    spi.max_speed_hz = speed
    spi.mode = 0
    spi.bits_per_word = 8

    pkt = encode_packet(PING, 0, 1, b"")
    # 发 1 次 PING
    resp = bytes(spi.xfer2(list(pkt)))
    time.sleep(0.05)
    # drain 32 字节
    buf = bytes(spi.xfer2([0] * 32))
    time.sleep(0.05)
    combined = resp + buf
    print(f"[{speed} Hz] PING resp: {resp.hex()}")
    # 找 5250（PONG=0102 或 INPUT_EVENT=0111）
    idx = combined.find(b"\x52\x50")
    if idx >= 0:
        print(f"[{speed} Hz] found MAGIC at {idx}: {combined[idx:idx+16].hex()}")
    else:
        print(f"[{speed} Hz] no MAGIC found")
    spi.close()
