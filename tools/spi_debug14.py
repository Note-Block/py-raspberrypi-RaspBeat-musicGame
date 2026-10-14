"""SPI 诊断14：用 SpiFpgaLink 的配置手动发 PING + drain，对比裸 spidev。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import spidev
from config import CONFIG
from hardware.fpga_protocol import PING, PONG, encode_packet

spi = spidev.SpiDev()
spi.open(CONFIG.HARDWARE.SPI_BUS, CONFIG.HARDWARE.SPI_DEVICE)
spi.max_speed_hz = CONFIG.HARDWARE.SPI_SPEED_HZ
spi.mode = CONFIG.HARDWARE.SPI_MODE
spi.bits_per_word = 8

pkt = encode_packet(PING, 0, 1, b"")
print("PING:", pkt.hex())
resp = bytes(spi.xfer2(list(pkt)))
print("resp:", resp.hex())
time.sleep(0.001)  # 1ms 等待
buf = bytes(spi.xfer2([0x00] * 32))
print("drain:", buf.hex())
print()
print("PONG 期望:", encode_packet(PONG, 0, 0, b"").hex())
spi.close()
