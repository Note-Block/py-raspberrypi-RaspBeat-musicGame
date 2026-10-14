"""SPI 诊断13：发 PING + drain，精确打印每个字节。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import spidev
from hardware.fpga_protocol import PING, PONG, encode_packet

spi = spidev.SpiDev()
spi.open(0, 0)
spi.max_speed_hz = 2000000
spi.mode = 0
spi.bits_per_word = 8

pkt = encode_packet(PING, 0, 1, b"")
resp = bytes(spi.xfer2(list(pkt)))
print("resp:", resp.hex())
time.sleep(0.05)
buf = bytes(spi.xfer2([0x00] * 20))
print("drain:", buf.hex())
print()
print("drain 逐字节:")
for i, x in enumerate(buf):
    print(f"  [{i:2d}] 0x{x:02x}")
print()
print("PONG 期望:", encode_packet(PONG, 0, 0, b"").hex())
spi.close()
