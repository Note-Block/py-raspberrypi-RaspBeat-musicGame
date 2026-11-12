"""播放完整 MIDI 试听：所有轨道都作为音乐播放（保留 +12 音高补偿）。

用法：python3 tools/test_play_midi.py <midi 文件路径 | song_id>
- 参数是存在的 .mid 文件 -> 直接播放该文件（全部轨道，不检测谱面/休息轨）。
- 参数是 song_id -> 播放 song/<song_id>/<song_id>.mid（同样全轨播放）。
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from config import CONFIG
from content.midi_parser import parse_midi_full
from audio.voice_allocator import allocate_voices
from audio.audio_scheduler import AudioScheduler
from hardware.fpga_link import SpiFpgaLink


def resolve_midi(arg: str) -> Path:
    path = Path(arg)
    if path.is_file():
        return path
    song_midi = CONFIG.PATHS.SONG_DIR / arg / f"{arg}.mid"
    if song_midi.is_file():
        return song_midi
    raise FileNotFoundError(
        f"找不到 MIDI 文件：{arg}（不是文件，也不是 song/<id>/<id>.mid）")


def main():
    if len(sys.argv) < 2:
        print("用法: python3 tools/test_play_midi.py <midi 文件路径 | song_id>")
        return
    try:
        midi_path = resolve_midi(sys.argv[1])
    except FileNotFoundError as exc:
        print("ERROR:", exc)
        return
    print(f"解析完整 MIDI: {midi_path}")
    tempo_map, notes = parse_midi_full(midi_path)
    print(f"  全轨道音符数: {len(notes)}  总时长: {tempo_map.total_ms/1000:.1f}s")

    if not notes:
        print("无音符，跳过播放")
        return

    events = allocate_voices(notes)
    print(f"  分配后音频事件数: {len(events)}")

    link = SpiFpgaLink()
    if not link.ping():
        print("ERROR: FPGA PING 失败")
        return

    link.clear_audio()   # 清掉上次运行残留的旧事件（防"不响"）
    time.sleep(0.01)
    link.start_game()
    time.sleep(0.05)
    _, status = link.poll()
    print(f"game_tick 基准 = {status.game_tick}")

    sched = AudioScheduler(link, events)
    print(f"开始播放（约 {tempo_map.total_ms/1000:.1f}s）...")
    t0 = time.time()
    last_horizon = 0
    while time.time() - t0 < tempo_map.total_ms / 1000 + 2:
        _, status = link.poll()
        cur = status.game_tick
        sched.update(cur, status)
        if status.audio_horizon != last_horizon:
            print(f"  [t+{time.time()-t0:5.1f}s] game_tick={cur} audio_horizon={status.audio_horizon}")
            last_horizon = status.audio_horizon
        time.sleep(0.05)
    print("播放结束")
    link.close()


if __name__ == "__main__":
    main()
