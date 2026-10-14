"""SPI 诊断6：发 PING，drain，找 PONG 或解析状态。

协议：PING=0x01, PONG=0x02。
parser_diag 字节：0xAA=空闲, 0x50=解析成功, 0xE0|code=解析失败。
"""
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
print("PING packet:", pkt.hex())

# 发 PING（13 字节）
resp = bytes(spi.xfer2(list(pkt)))
print("resp:", resp.hex())

time.sleep(0.05)
# drain 64 字节
buf = bytes(spi.xfer2([0x00] * 64))
print("drain:", buf.hex())

combined = resp + buf
# 找 PONG
i = combined.find(b"\x52\x50\x01\x02")
if i >= 0:
    print("PONG found at", i, ":", combined[i:i+16].hex())
else:
    print("no PONG")

# 找任意 MAGIC
j = combined.find(b"\x52\x50")
if j >= 0:
    print("MAGIC at", j, ":", combined[j:j+16].hex())
spi.close()
