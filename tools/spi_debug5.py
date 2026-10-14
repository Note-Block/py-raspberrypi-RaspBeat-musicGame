"""SPI 诊断5：清晰回显测试。发固定字节，打印十六进制，无中文。"""
import spidev

spi = spidev.SpiDev()
spi.open(0, 0)
spi.max_speed_hz = 500000
spi.mode = 0
spi.bits_per_word = 8

tx = [0xDE, 0xAD, 0xBE, 0xEF, 0x12, 0x34, 0x56, 0x78]
rx = bytes(spi.xfer2(tx))
print("TX=" + bytes(tx).hex())
print("RX=" + rx.hex())
spi.close()
