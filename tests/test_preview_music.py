"""预览音乐播放器：200ms 延迟、循环、RANDOM、静音。"""
from dataclasses import replace
from pathlib import Path

from config import CONFIG, ms_to_tick
from content.models import MusicNote, SongMeta, SongPackage, TempoMap
from audio.preview_music import PreviewMusicPlayer
from hardware.fpga_link import FakeFpgaLink

T = ms_to_tick


def make_pkg(preview_start_ms=1000, preview_end_ms=3000):
    meta = SongMeta(
        song_id="t", title="Test", artist="A", chart_author="C",
        preview_start_ms=preview_start_ms, preview_end_ms=preview_end_ms,
        midi_path=Path("x.mid"), json_path=Path("x.json"), cover_path=Path("x.png"),
    )
    tm = TempoMap(ticks_per_beat=96, tempo_events=[(0, 500000)], total_ticks=96 * 64)
    music = tuple(
        MusicNote(start_time=T(500 + 500 * i), end_time=T(500 + 500 * i + 300),
                  midi_note=60 + i, track_index=0, channel=1, source_index=i)
        for i in range(12)
    )
    return SongPackage(meta=meta, tempo_map=tm, music_notes=music, chart_notes=(), bpm=120.0)


def _status(fpga):
    return fpga.poll()[1]


def test_preview_waits_200ms_then_plays():
    fpga = FakeFpgaLink()
    p = PreviewMusicPlayer(fpga)
    pkg = make_pkg()
    p.request_song(pkg, now_ms=0)
    assert not p.active
    p.update(100, _status(fpga))          # 未到 200ms
    assert not p.active
    p.update(CONFIG.TIMING.PREVIEW_DELAY_MS, _status(fpga))
    assert p.active and p.song_id == "t"
    assert fpga._audio_sent                # 已发送首批事件


def test_preview_switch_restarts_delay():
    fpga = FakeFpgaLink()
    p = PreviewMusicPlayer(fpga)
    p.request_song(make_pkg(), now_ms=0)
    p.update(150, _status(fpga))
    # 150ms 时又切歌：延迟重新计时（原请求作废）
    p.request_song(make_pkg(), now_ms=150)
    p.update(250, _status(fpga))          # 距第二次切歌只有 100ms
    assert not p.active
    p.update(350, _status(fpga))          # 距第二次切歌 200ms
    assert p.active


def test_preview_stop_cancels_pending():
    fpga = FakeFpgaLink()
    p = PreviewMusicPlayer(fpga)
    p.request_song(make_pkg(), now_ms=0)
    p.stop()
    p.update(1000, _status(fpga))
    assert not p.active
    assert fpga._audio_sent == []


def test_preview_loops():
    fpga = FakeFpgaLink()
    p = PreviewMusicPlayer(fpga)
    pkg = make_pkg(preview_start_ms=1000, preview_end_ms=3000)  # loop 2s
    p.request_song(pkg, now_ms=0)
    p.update(CONFIG.TIMING.PREVIEW_DELAY_MS, _status(fpga))
    assert p.active
    loop_tick = p._loop_tick
    assert loop_tick == T(2000)
    # 推进到第 2 个循环之后，应继续有事件入队（时间超过 1 个循环）
    fpga.advance(4500)
    p.update(CONFIG.TIMING.PREVIEW_DELAY_MS + 4500, _status(fpga))
    targets = [e.target_time for e in fpga._audio_sent]
    assert max(targets) > loop_tick      # 跨过第一循环
    assert all(t >= 0 for t in targets)


def test_preview_mute_sends_nothing_but_advances():
    fpga = FakeFpgaLink()
    p = PreviewMusicPlayer(fpga, mute=True)
    p.request_song(make_pkg(), now_ms=0)
    p.update(CONFIG.TIMING.PREVIEW_DELAY_MS, _status(fpga))
    assert p.active
    assert fpga._audio_sent == []
    assert p.cursor > 0                  # 游标推进（时间轴照常走）


def test_preview_random_uses_check_random_mid():
    fpga = FakeFpgaLink()
    p = PreviewMusicPlayer(fpga)
    p.request_random(now_ms=0)
    p.update(CONFIG.TIMING.PREVIEW_DELAY_MS, _status(fpga))
    assert p.active and p.song_id == "RANDOM"
    assert fpga._audio_sent


def test_preview_empty_range_stays_silent():
    fpga = FakeFpgaLink()
    p = PreviewMusicPlayer(fpga)
    # 1ms 占位区间 -> 无可用事件
    p.request_song(make_pkg(preview_start_ms=1, preview_end_ms=2), now_ms=0)
    p.update(CONFIG.TIMING.PREVIEW_DELAY_MS, _status(fpga))
    assert not p.active
    assert fpga._audio_sent == []
