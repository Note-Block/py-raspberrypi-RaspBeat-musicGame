"""蜂鸣器测试：依次激活 8 个 Voice（每个 1s、不同音高），循环播放，
每轮之间停 2s。Ctrl+C 停止。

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
DURATION = 1000     # 每个音长 1s（1000 tick）
NOTE_GAP = 2000     # 相邻音起始间隔 200ms（2000 tick）
PAUSE_S = 2.0       # 每轮结束后的静音间隔

# 一轮 = 8 音全部放完（最后一个音起始 + 音长）：0.2s * 7 + 1.0s = 2.4s
CYCLE_TICKS = 7 * NOTE_GAP + DURATION


def schedule_cycle(link, base):
    events = []
    for i in range(8):
        target = base + 1000 + i * NOTE_GAP
        events.append(AudioEvent(
            target_time=target,
            voice_id=i,
            midi_note=NOTES[i],
            duration=DURATION,
            sequence=i,
        ))
    link.send_audio_events(events)
    return base + 1000 + CYCLE_TICKS


def main():
    link = SpiFpgaLink()
    if not link.ping():
        print("ERROR: FPGA PING 失败")
        return

    link.start_game()
    time.sleep(0.05)

    loop = 0
    try:
        while True:
            _, status = link.poll()
            base = status.game_tick
            end_tick = schedule_cycle(link, base)
            loop += 1
            print(f"第 {loop} 轮开始 (tick={base})，8 音依次响，每轮间隔 {PAUSE_S:.0f}s，Ctrl+C 停止")
            time.sleep((end_tick - base) / 10000 + PAUSE_S)
    except KeyboardInterrupt:
        print("\n停止，清理音频...")

    link.clear_audio()
    link.close()
    print("done")


if __name__ == "__main__":
    main()
