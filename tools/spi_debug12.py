"""SPI 诊断12：直接调用 SpiFpgaLink.ping()，模拟真实通信。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from hardware.fpga_link import SpiFpgaLink
from hardware import fpga_protocol as P

link = SpiFpgaLink()
print("=== ping() ===")
ok = link.ping()
print("ping result:", ok)

# 手动发送 PING，然后逐个 drain 观察
print("=== manual PING + drain ===")
link._send_packet(P.PING)
for i in range(16):
    pkts = link._drain(1)
    # 打印原始 rx 缓冲
    if i < 4:
        print(f"drain[{i}]: rx_len={len(link._rx)} rx={link._rx[:16].hex()}")
    if pkts:
        for p in pkts:
            print(f"  got pkt type=0x{p.pkt_type:02x} seq={p.sequence}")
        break
print("final rx:", link._rx[:32].hex())
link.close()
