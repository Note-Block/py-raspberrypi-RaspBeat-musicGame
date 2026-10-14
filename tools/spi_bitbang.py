"""bit-bang SPI 诊断：手动控制 SCLK/CS/MOSI，逐 bit 读 MISO。

用于排除 spidev 驱动的时序问题，精确观察 FPGA 的 MISO 输出。
接线（Pi 4B）：
  GPIO8  = CE0 (CS)
  GPIO10 = MOSI
  GPIO9  = MISO
  GPIO11 = SCLK
"""
import time

try:
    import RPi.GPIO as GPIO
    print("using RPi.GPIO")
except ImportError:
    GPIO = None

CS = 8
MOSI = 10
MISO = 9
SCLK = 11


def bitbang_rw(tx_bytes, mode=0):
    """Mode 0: CPOL=0, CPHA=0. 上升沿采样，下降沿改变数据。"""
    out = []
    GPIO.output(SCLK, 0)
    GPIO.output(CS, 1)
    time.sleep(0.01)
    GPIO.output(CS, 0)  # 开始事务
    time.sleep(0.001)

    for byte in tx_bytes:
        rx = 0
        for i in range(8):
            bit = (byte >> (7 - i)) & 1
            GPIO.output(MOSI, bit)   # 下降沿前准备好 MOSI
            time.sleep(0.0005)
            GPIO.output(SCLK, 0)     # 下降沿
            time.sleep(0.0005)
            GPIO.output(SCLK, 1)     # 上升沿：从机采样 MOSI，主机采样 MISO
            time.sleep(0.0005)
            rxbit = GPIO.input(MISO)
            rx = (rx << 1) | rxbit
        out.append(rx)

    GPIO.output(SCLK, 0)
    GPIO.output(CS, 1)  # 结束事务
    return bytes(out)


def main():
    if GPIO is None:
        print("NO RPi.GPIO")
        return

    GPIO.setmode(GPIO.BCM)
    GPIO.setup(CS, GPIO.OUT, initial=1)
    GPIO.setup(MOSI, GPIO.OUT, initial=0)
    GPIO.setup(SCLK, GPIO.OUT, initial=0)
    GPIO.setup(MISO, GPIO.IN)

    print("--- 事务1：发 16 个 0x00 ---")
    r = bitbang_rw([0x00] * 16)
    print("rx:", r.hex())

    print("--- 事务2：发 16 个 0xFF ---")
    r = bitbang_rw([0xFF] * 16)
    print("rx:", r.hex())

    print("--- 事务3：发 PING 包(13字节) ---")
    # PING = 52 50 01 02 00 04 00 00 00 00 + crc
    pkt = bytes([0x52, 0x50, 0x01, 0x02, 0x00, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00])
    r = bitbang_rw(list(pkt))
    print("rx:", r.hex())

    # 读 MISO 空闲电平
    GPIO.output(CS, 1)
    time.sleep(0.01)
    print("MISO idle (CS=1):", GPIO.input(MISO))

    GPIO.cleanup()


if __name__ == "__main__":
    main()
