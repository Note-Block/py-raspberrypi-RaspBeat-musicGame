"""连续 3 次新建连接，每次 ping 5 次，观察第一次 ping 的失败模式。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from hardware.fpga_link import SpiFpgaLink

for run in range(3):
    link = SpiFpgaLink()
    results = []
    for i in range(5):
        ok = link.ping()
        results.append(ok)
        time.sleep(0.05)
    print(f"run{run}: {results}")
    link.close()
    time.sleep(0.3)
