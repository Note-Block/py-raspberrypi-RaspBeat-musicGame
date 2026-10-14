"""SPI 诊断9：发 PING 后逐字节 drain，定位 tx_fifo 读指针偏移。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import spidev
from hardware.fpga_protocol import PING, encode_packet

spi = spidev.SpiDev()
spi.open(0, 0)
spi.max_speed_hz = 1000000
spi.mode = 0
spi.bits_per_word = 8

pkt = encode_packet(PING, 0, 1, b"")
resp = bytes(spi.xfer2(list(pkt)))
print("resp:", resp.hex())
time.sleep(0.1)

# 逐字节 drain 16 次
out = b""
for i in range(16):
    b = bytes(spi.xfer2([0x00]))
    out += b
print("drain16:", out.hex())
print("期望 PONG:", encode_packet(2, 0, 0, b"").hex())
spi.close()
