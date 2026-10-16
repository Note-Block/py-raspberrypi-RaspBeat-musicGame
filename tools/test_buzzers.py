"""蜂鸣器测试：依次激活 8 个 Voice（每个 1.2s、不同音高、停 0.3s）。

Voice 1~8 分别对应 FPGA JA Pmod 的 JA1/2/3/4/7/8/9/10。
1 tick = 100us。
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from hardware.fpga_link import SpiFpgaLink
from content.models import AudioEvent

# 每个 Voice 用递增音高，方便耳朵区分
NOTES = [72, 74, 76, 77, 79, 81, 83, 84]  # C5 D5 E5 F5 G5 A5 B5 C6
DURATION = 1000   # 响
INTERVAL = 2000   # 停


def main():
    link = SpiFpgaLink()
    if not link.ping():
        print("ERROR: FPGA PING 失败")
        return

    link.start_game()
    time.sleep(0.05)

    _, status = link.poll()
    base = status.game_tick
    print(f"game_tick 基准 = {base}")

    events = []
    for i in range(8):
        target = base + 1000 + i * INTERVAL
        events.append(AudioEvent(
            target_time=target,
            voice_id=i,
            midi_note=NOTES[i],
            duration=DURATION,
            sequence=i,
        ))
        print(f"  Voice{i + 1} (音高 {NOTES[i]}): t+{(target - base) / 10:.0f}ms 响")

    link.send_audio_events(events)
    print("开始播放，请听并数一共响了几次...")
    time.sleep(14.0)

    link.close()
    print("done")


if __name__ == "__main__":
    main()
