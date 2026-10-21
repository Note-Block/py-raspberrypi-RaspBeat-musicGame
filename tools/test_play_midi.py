"""播放 MIDI 测试：加载歌曲 -> 分配 Voice -> 发送到 FPGA 播放。

用法：python3 tools/test_play_midi.py [song_id]
默认 song_id=testSong。
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from config import tick_to_ms
from content.song_loader import load_song
from audio.voice_allocator import allocate_voices
from audio.audio_scheduler import AudioScheduler
from hardware.fpga_link import SpiFpgaLink


def main():
    song_id = sys.argv[1] if len(sys.argv) > 1 else "testSong"
    print(f"加载歌曲 {song_id} ...")
    result = load_song(song_id)
    if not result.is_valid:
        print("加载失败:", [str(e) for e in result.errors])
        return
    package = result.package
    print(f"  标题: {package.meta.title}  音符数: {len(package.music_notes)}")
    total_ms = package.tempo_map.total_ms
    print(f"  总时长: {total_ms/1000:.1f}s")

    events = allocate_voices(list(package.music_notes))
    print(f"  分配后音频事件数: {len(events)}")

    if not events:
        print("无音乐音符，跳过播放")
        return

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
    # 先一次性发送前 3000ms 内的事件，后续滚动补充
    print("开始播放（约", f"{total_ms/1000:.1f}s）...")
    t0 = time.time()
    last_horizon = 0
    while time.time() - t0 < total_ms / 1000 + 2:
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
