"""GameSession 集成测试（FakeFpgaLink，无真实硬件）。"""
from pathlib import Path

from config import CONFIG, ms_to_tick
from content.models import (
    ChartNote, InputType, JudgmentType, Key, NoteType, SongMeta, SongPackage, TempoMap,
)
from core.game_clock import GameClock
from gameplay.game_session import GameSession
from hardware.fpga_link import FakeFpgaLink

T = ms_to_tick


def make_pkg(notes):
    meta = SongMeta(
        song_id="t", title="Test", artist="A", chart_author="C",
        preview_start_ms=0, preview_end_ms=1000,
        midi_path=Path("x.mid"), json_path=Path("x.json"), cover_path=Path("x.png"),
    )
    tm = TempoMap(ticks_per_beat=96, tempo_events=[(0, 500000)], total_ticks=96 * 4)
    return SongPackage(meta=meta, tempo_map=tm, music_notes=(), chart_notes=tuple(notes), bpm=120.0)


def new_session(notes):
    fpga = FakeFpgaLink()
    clock = GameClock()
    sess = GameSession(make_pkg(notes), fpga, clock)
    sess.prepare()
    sess.start_playing()
    return sess, fpga, clock


def test_single_pure():
    sess, fpga, _ = new_session([ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000))])
    fpga.advance(1000)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(1000))
    sess.tick()
    assert sess.pure == 1
    assert sess.health.value == CONFIG.JUDGE.START_HEALTH + CONFIG.JUDGE.PURE_HEALTH
    assert sess.combo.current == 1
    result = sess.finish("2026-01-01T00:00:00")
    assert result.score == 1000
    assert result.status.value == "P"


def test_single_far():
    sess, fpga, _ = new_session([ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000))])
    # 取 FAR 窗口正半区中间：+PURE ~ +FAR 之间
    off = CONFIG.JUDGE.PURE_WINDOW_MS + (CONFIG.JUDGE.FAR_WINDOW_MS - CONFIG.JUDGE.PURE_WINDOW_MS) // 2
    fpga.advance(1000 + off)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(1000 + off))
    sess.tick()
    assert sess.far == 1
    assert sess.pure == 0


def test_single_auto_lost():
    sess, fpga, _ = new_session([ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000))])
    fpga.advance(1000 + CONFIG.JUDGE.FAR_WINDOW_MS + 10)  # 超过 FAR 窗口未按 -> 自动 LOST
    sess.tick()
    assert sess.lost == 1
    assert sess.health.value == CONFIG.JUDGE.START_HEALTH + CONFIG.JUDGE.LOST_HEALTH


def test_long_head_tail_pure():
    sess, fpga, _ = new_session([
        ChartNote(note_id=0, lane=1, type=NoteType.LONG, head_time=T(1000), tail_time=T(2000))
    ])
    fpga.advance(1000)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(1000))
    sess.tick()
    assert sess.pure == 1  # Head
    fpga.advance(1000)
    fpga.inject_input(Key.K1, InputType.UP, game_tick=T(2000))
    sess.tick()
    assert sess.pure == 2  # Head + Tail


def test_long_head_lost_forces_tail_lost():
    sess, fpga, _ = new_session([
        ChartNote(note_id=0, lane=1, type=NoteType.LONG, head_time=T(1000), tail_time=T(2000))
    ])
    fpga.advance(1000 + CONFIG.JUDGE.FAR_WINDOW_MS + 10)  # Head 超过 FAR 窗口未按
    sess.tick()
    assert sess.lost == 2  # Head LOST + Tail LOST
    assert sess.health.value == CONFIG.JUDGE.START_HEALTH + 2 * CONFIG.JUDGE.LOST_HEALTH


def test_early_down_ignored():
    sess, fpga, _ = new_session([ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000))])
    fpga.advance(800)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(800))  # -200ms，过早忽略
    sess.tick()
    assert sess.pure == 0 and sess.lost == 0 and sess.far == 0


def test_autoplay_jitter_play_b_full_run():
    """模拟人（±(IGNORE+20)ms）：全曲跑完，P/F/L 混合且总和=判定单元数；血量归零不提前结束。"""
    import random
    from content.song_loader import load_song
    pkg = load_song("testSong").package
    random.seed(42)
    fpga = FakeFpgaLink()
    jitter = CONFIG.JUDGE.TOO_EARLY_IGNORE_MS + 20  # 跨越 PURE/FAR/LOST 全部区间
    sess = GameSession(pkg, fpga, GameClock(), autoplay=True, start_delay_ms=0,
                       autoplay_jitter_ms=jitter, invincible=True)
    sess.prepare()
    sess.start_playing()
    t = 0
    max_ms = int(pkg.total_ms) + 7000
    while sess.state != GameSession.ENDED and t < max_ms:
        fpga.advance(10)
        sess.tick()
        t += 10
    assert sess.state == GameSession.ENDED
    assert sess.pure + sess.far + sess.lost == sess.total_judgments
    assert sess.pure > 0 and sess.far > 0 and sess.lost > 0  # 抖动产生混合判定
    assert sess.health.value == 0  # 血量可归零但不提前结束


def test_autoplay_mute_sends_no_audio():
    """静音播放：游标推进但不发送音频事件。"""
    from content.song_loader import load_song
    pkg = load_song("testSong").package
    fpga = FakeFpgaLink()
    sess = GameSession(pkg, fpga, GameClock(), autoplay=True, start_delay_ms=0, mute=True)
    sess.prepare()
    sess.start_playing()
    t = 0
    max_ms = int(pkg.total_ms) + 7000
    while sess.state != GameSession.ENDED and t < max_ms:
        fpga.advance(10)
        sess.tick()
        t += 10
    assert sess.state == GameSession.ENDED
    assert fpga._audio_sent == []  # 静音：零发送


def test_autoplay_mute_lookahead_cursor_advances():
    """静音模式下调度游标仍推进（事件被消费丢弃，不阻塞循环）。"""
    from content.song_loader import load_song
    pkg = load_song("testSong").package
    fpga = FakeFpgaLink()
    sess = GameSession(pkg, fpga, GameClock(), autoplay=True, start_delay_ms=0, mute=True)
    sess.prepare()
    sess.start_playing()
    assert sess.scheduler.cursor >= 0
    # 推进过整个事件表：游标走完，无音频发送
    total = len(sess.audio_events)
    for _ in range(0, int(pkg.total_ms) + 8000, 10):
        fpga.advance(10)
        sess.tick()
        if sess.state == GameSession.ENDED:
            break
    assert sess.scheduler.cursor == total
    assert fpga._audio_sent == []


def test_invincible_real_play_no_death():
    """-play C 语义：真实按键 + 不死——血量归零不结束，直到歌曲打完才 ENDED。"""
    from content.song_loader import load_song
    pkg = load_song("testSong").package
    fpga = FakeFpgaLink()
    sess = GameSession(pkg, fpga, GameClock(), autoplay=False, start_delay_ms=0,
                       invincible=True)
    sess.prepare()
    sess.start_playing()
    t = 0
    max_ms = int(pkg.total_ms) + 7000
    hit_zero = False
    while sess.state != GameSession.ENDED and t < max_ms:
        fpga.advance(10)
        sess.tick()
        t += 10
        if sess.health.value <= 0 and not hit_zero:
            hit_zero = True
            assert sess.state == GameSession.PLAYING  # 首次血量归零不结束
    assert hit_zero  # 无输入必然血量归零
    assert sess.state == GameSession.ENDED  # 歌曲自然结束
    assert sess.lost == sess.total_judgments  # 无输入全 LOST


def test_normal_play_dies_on_zero_health():
    """--no-autoplay 语义：真实按键 + 会死——血量归零立即 ENDED。"""
    from content.song_loader import load_song
    pkg = load_song("testSong").package
    fpga = FakeFpgaLink()
    sess = GameSession(pkg, fpga, GameClock(), autoplay=False, start_delay_ms=0)
    sess.prepare()
    sess.start_playing()
    t = 0
    max_ms = int(pkg.total_ms) + 7000
    ended_early = False
    while sess.state != GameSession.ENDED and t < max_ms:
        fpga.advance(10)
        sess.tick()
        t += 10
        if sess.state == GameSession.ENDED and t < max_ms - 1000:
            ended_early = True
    assert ended_early  # 血量归零提前结束（远早于歌曲自然结束）
