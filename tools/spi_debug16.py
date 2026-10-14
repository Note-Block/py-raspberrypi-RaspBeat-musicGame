"""SPI 诊断16：测试 sync_time 和 poll（TIME_STATUS / INPUT_EVENT）。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from hardware.fpga_link import SpiFpgaLink

link = SpiFpgaLink()

print("=== ping ===")
print("ping:", link.ping())

print("=== sync_time (SYNC_REQ -> TIME_STATUS) ===")
t1 = link.sync_time()
time.sleep(0.05)
t2 = link.sync_time()
print("system_tick t1=%d t2=%d (差应约 50ms*10000=500000 tick)" % (t1, t2))

print("=== poll (TIME_REQ -> TIME_STATUS + INPUT_EVENT) ===")
for i in range(3):
    events, status = link.poll()
    print(f"poll[{i}]: events={len(events)} game_tick={status.game_tick} system_tick={status.system_tick}")

link.close()
