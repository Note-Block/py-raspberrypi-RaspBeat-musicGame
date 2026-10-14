"""按键测试（人机交互）：实时显示 FPGA K1~K5 按键事件。

流程：
1. 连接 FPGA，循环 poll()。
2. 提示用户按指定键，检测按下/释放事件。
3. 依次测试 K1~K5，最后总结。

事件类型：DOWN=1（按下），UP=0（释放）。
键 ID：0=K1, 1=K2, 2=K3, 3=K4, 4=K5。
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from hardware.fpga_link import SpiFpgaLink
from content.models import InputType

KEY_NAMES = ["K1", "K2", "K3", "K4", "K5"]


def read_events(link, duration: float):
    """在 duration 秒内轮询，返回收到的按键事件。"""
    events = []
    deadline = time.time() + duration
    while time.time() < deadline:
        evs, _ = link.poll()
        events.extend(evs)
        time.sleep(0.005)
    return events


def main():
    link = SpiFpgaLink()
    print("=== RaspBeat 按键测试 ===")
    if not link.ping():
        print("ERROR: FPGA PING 失败，请检查接线/固化。")
        return
    print("FPGA 连接正常。")
    print()
    print("测试说明：")
    print("  - 每个键测试 5 秒：按下再松开。")
    print("  - 事件 DOWN=按下, UP=松开。")
    print()

    all_ok = True
    for key_id in range(1, 6):
        name = KEY_NAMES[key_id - 1]
        print(f"--- 请按 {name} 并松开（5 秒内）---")
        events = read_events(link, 5.0)
        # 只看当前键的事件
        mine = [e for e in events if e.key == key_id]
        if mine:
            for e in mine:
                kind = "按下" if e.type == InputType.DOWN else "松开"
                print(f"  {name}: {kind} (game_tick={e.game_tick} sys_tick={e.system_tick})")
            ok = any(e.type == InputType.DOWN for e in mine)
            print(f"  {name}: {'OK' if ok else '未检测到按下'}")
            all_ok = all_ok and ok
        else:
            print(f"  {name}: 未检测到事件（未按？）")
            all_ok = False
        print()

    print("=== 按键测试结束 ===")
    if all_ok:
        print("结果：全部 5 键检测到按下事件 ✅")
    else:
        print("结果：部分键未检测到，请检查按键接线。")
    link.close()


if __name__ == "__main__":
    main()
