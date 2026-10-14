"""SPI 诊断4：回显测试。发递增字节，观察 FPGA 是否回显（有 1 字节流水延迟）。"""
import time
import spidev

spi = spidev.SpiDev()
spi.open(0, 0)
spi.max_speed_hz = 500000
spi.mode = 0
spi.bits_per_word = 8

# 发送递增字节 0x00..0x0F
tx = list(range(16))
rx = bytes(spi.xfer2(tx))
print("tx:", bytes(tx).hex())
print("rx:", rx.hex())
print("期望回显（1字节延迟）: aa 00 01 02 03 04 05 06 07 08 09 0a 0b 0c 0d 0e")
spi.close()
