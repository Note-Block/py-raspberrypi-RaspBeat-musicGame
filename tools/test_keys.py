"""按键测试（自由模式，人机交互友好）：30 秒内自由按 K1~K5，实时收集并总结。

键 ID：K1=1, K2=2, K3=3, K4=4, K5=5。
事件类型：DOWN=1（按下），UP=2（松开）。
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from hardware.fpga_link import SpiFpgaLink
from content.models import InputType

KEY_NAMES = {1: "K1", 2: "K2", 3: "K3", 4: "K4", 5: "K5"}
DURATION = 30.0


def main():
    link = SpiFpgaLink()
    print("=== RaspBeat 按键测试（30 秒自由模式）===")
    if not link.ping():
        print("ERROR: FPGA PING 失败，请检查接线/固化。")
        return
    print("FPGA 连接正常。")
    print("请开始依次按 K1~K5（每个键按下再松开），共 30 秒...")
    print()

    events_by_key = {k: [] for k in range(1, 6)}
    t0 = time.time()
    deadline = t0 + DURATION
    while time.time() < deadline:
        evs, _ = link.poll()
        for e in evs:
            if e.key in events_by_key:
                events_by_key[e.key].append(e)
                kind = "按下" if e.type == InputType.DOWN else "松开"
                print(f"  [t+{time.time()-t0:4.1f}s] {KEY_NAMES[e.key]}: {kind}")
        time.sleep(0.005)

    print()
    print("=== 按键测试结束，总结 ===")
    all_ok = True
    for k in range(1, 6):
        evs = events_by_key[k]
        downs = [e for e in evs if e.type == InputType.DOWN]
        ups = [e for e in evs if e.type == InputType.UP]
        name = KEY_NAMES[k]
        if evs:
            print(f"  {name}: 按下 {len(downs)} 次, 松开 {len(ups)} 次")
            if not downs:
                print(f"    WARN {name} 未检测到按下")
                all_ok = False
        else:
            print(f"  {name}: 未检测到事件（未按？）")
            all_ok = False

    if all_ok:
        print("结果：全部 5 键检测到按下 OK")
    else:
        print("结果：部分键未检测到，请检查按键接线或重新测试。")
    link.close()


if __name__ == "__main__":
    main()