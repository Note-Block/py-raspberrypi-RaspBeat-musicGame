"""ping 多次测试：验证 flash 启动后首次通信的稳定性。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from hardware.fpga_link import SpiFpgaLink

link = SpiFpgaLink()
for i in range(5):
    ok = link.ping()
    print(f"ping[{i}]: {ok}")
    time.sleep(0.1)
link.close()
