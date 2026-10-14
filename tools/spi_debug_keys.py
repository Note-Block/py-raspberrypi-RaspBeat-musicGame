"""按键电平诊断：实时读取 key_sync（K1~K5 同步电平），验证按键物理连接。

用法：python3 tools/spi_debug_keys.py
持续发 0x00 读诊断字节，打印低 5 位（bit0=K1 ... bit4=K5）。
按键按下时对应 bit 应变 1。
"""
import time
import spidev

spi = spidev.SpiDev()
spi.open(0, 0)
spi.max_speed_hz = 2000000
spi.mode = 0
spi.bits_per_word = 8

print("实时按键电平（bit0=K1 .. bit4=K5），按 Ctrl+C 退出")
print("按任意键观察对应 bit 是否变 1 ...")
print()

last = -1
try:
    while True:
        # 发 0x00，读诊断字节（tx_fifo 空时输出 key_sync）
        b = bytes(spi.xfer2([0x00] * 2))[0]
        if b != last:
            bits = [(i + 1, (b >> i) & 1) for i in range(5)]
            print(f"  字节=0x{b:02x}  " + "  ".join(f"K{k}={v}" for k, v in bits))
            last = b
        time.sleep(0.02)
except KeyboardInterrupt:
    print("\n退出")
finally:
    spi.close()
