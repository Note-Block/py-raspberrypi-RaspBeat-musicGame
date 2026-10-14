"""SPI 诊断3：只发 0x00（不发 PING），观察 tx_fifo 空时的诊断字节。

期望：tx_fifo 空 -> 每个字节都输出 0xAA（10101010）。
如果读到 aa aa aa... 说明 TX 时序完全正确。
"""
import sys
import time
import spidev

for speed in (100000, 500000, 1000000, 2000000):
    spi = spidev.SpiDev()
    spi.open(0, 0)
    spi.max_speed_hz = speed
    spi.mode = 0
    spi.bits_per_word = 8

    # 事务1：发 16 个 0x00，读 16 字节
    r1 = bytes(spi.xfer2([0x00] * 16))
    time.sleep(0.02)
    # 事务2：发 16 个 0xFF，读 16 字节
    r2 = bytes(spi.xfer2([0xFF] * 16))
    print(f"[{speed} Hz] 0x00-> {r1.hex()}")
    print(f"[{speed} Hz] 0xFF-> {r2.hex()}")
    spi.close()
