#!/usr/bin/env python3
"""结算音乐循环测试：验证 complete.mid / fail.mid 连续循环播放的衔接效果。

用法：
    python3 tools/test_score_music.py -c      # 成功音乐（res/score/complete.mid）循环
    python3 tools/test_score_music.py -f      # 失败音乐（res/score/fail.mid）循环
    python3 tools/test_score_music.py -c --fake   # 无硬件模拟（Windows 本机）

循环机制：把整首 MIDI 的音乐事件按总时长偏移复制，靠 AudioScheduler
的 3s 滚动 lookahead 持续送入 FPGA。每进入新循环会在终端打印 loop 序号，
用于对照听感判断循环衔接是否有缝隙。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from config import CONFIG, ms_to_tick  # noqa: E402
from audio.voice_allocator import allocate_voices  # noqa: E402
from content.midi_parser import parse_midi  # noqa: E402
from content.models import AudioEvent  # noqa: E402


class LoopPlayer:
    """把单循环事件按 loop_tick 偏移无限复制，滚动发送到 FPGA。"""

    def __init__(self, link, loop_events, loop_tick: int) -> None:
        self.link = link
        self.loop_events = sorted(loop_events, key=lambda e: (e.target_time, e.sequence))
        self.loop_tick = loop_tick
        self.events: list = []   # 扁平绝对时间事件（按序增长）
        self.cursor = 0
        self.high_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_HIGH_MS)
        self.low_tick = ms_to_tick(CONFIG.TIMING.AUDIO_LOOKAHEAD_LOW_MS)

    def _ensure_events(self, upto: int) -> None:
        """确保 events 覆盖到绝对时间 upto（整循环追加，避免无限增长）。"""
        n = len(self.loop_events)
        if n == 0:
            return
        while True:
            k = len(self.events) // n
            base = k * self.loop_tick
            if self.loop_events[0].target_time + base > upto:
                break
            for e in self.loop_events:
                self.events.append(AudioEvent(
                    target_time=e.target_time + base,
                    voice_id=e.voice_id,
                    midi_note=e.midi_note,
                    duration=e.duration,
                    sequence=e.sequence,
                ))

    def update(self, now: int, status) -> None:
        if status.audio_horizon < now + self.low_tick:
            high = now + self.high_tick
            self._ensure_events(high)
            batch = []
            while self.cursor < len(self.events) and self.events[self.cursor].target_time <= high:
                batch.append(self.events[self.cursor])
                self.cursor += 1
            if batch:
                self.link.send_audio_events(batch)


def main(argv) -> int:
    mode = None
    use_fake = False
    for a in argv:
        if a == "-c":
            mode = "complete"
        elif a == "-f":
            mode = "fail"
        elif a == "--fake":
            use_fake = True
    if mode is None:
        print(__doc__)
        return 2

    midi_path = CONFIG.PATHS.RES_DIR / "score" / f"{mode}.mid"
    parsed = parse_midi(midi_path)
    loop_events = allocate_voices(list(parsed.music_notes))
    loop_tick = ms_to_tick(parsed.tempo_map.total_ms)
    if not loop_events:
        print(f"{midi_path} 无音乐事件")
        return 1

    if use_fake:
        from hardware.fpga_link import FakeFpgaLink
        link = FakeFpgaLink()
        fpga = link
    else:
        from hardware.fpga_link import SpiFpgaLink
        link = SpiFpgaLink()
        fpga = link
        if not link.ping():
            print("ERROR: FPGA PING 失败")
            return 1

    print(f"循环播放 {midi_path.name}：{len(loop_events)} 事件 / "
          f"循环时长 {parsed.tempo_map.total_ms/1000:.1f}s，Ctrl+C 停止")
    fpga.clear_audio()   # 清掉上次运行残留的旧事件（防"不响"）
    time.sleep(0.01)
    fpga.start_game()
    time.sleep(0.05)

    player = LoopPlayer(link, loop_events, loop_tick)
    player.update(0, fpga.poll()[1])  # 预装首个循环

    last_loop = -1
    t0 = time.monotonic()
    try:
        while True:
            if use_fake:
                # 无硬件：时间用墙钟推进，status 只需 audio_horizon
                now = ms_to_tick(int((time.monotonic() - t0) * 1000))
                status = fpga.poll()[1]
            else:
                _, status = fpga.poll()
                now = status.game_tick
            player.update(now, status)
            cur_loop = now // loop_tick
            if cur_loop != last_loop:
                last_loop = cur_loop
                print(f"  -> 进入第 {cur_loop + 1} 次循环 (game_tick={now})")
            time.sleep(0.01)
    except KeyboardInterrupt:
        print("已停止")
    finally:
        fpga.stop_game()
        fpga.clear_audio()
        link.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
