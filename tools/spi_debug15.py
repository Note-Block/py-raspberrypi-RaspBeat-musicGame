"""SPI 诊断15：用 SpiFpgaLink 手动发 PING + drain，打印详细状态。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from hardware.fpga_link import SpiFpgaLink
from hardware import fpga_protocol as P

link = SpiFpgaLink()
print("=== send PING ===")
link._send_packet(P.PING)
print("rx after send:", link._rx.hex())
time.sleep(0.001)
print("=== drain 32 ===")
pkts = link._drain(32)
print("rx after drain:", link._rx.hex())
print("packets:", [hex(p.pkt_type) for p in pkts])
for p in pkts:
    print("  type=0x%02x seq=%d payload=%s" % (p.pkt_type, p.sequence, p.payload.hex()))
link.close()
