"""GameSession 集成测试（FakeFpgaLink，无真实硬件）。"""
from dataclasses import replace
from pathlib import Path

from config import CONFIG, ms_to_tick
from content.models import (
    ChartNote, Grade, InputType, JudgmentType, Key, MusicNote, NoteType, SongMeta,
    SongPackage, Status, TempoMap,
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


def make_pkg_full(notes, breaks=(), total_ms=30000):
    """可指定总时长与 track9 休息区间的包。"""
    meta = SongMeta(
        song_id="t", title="Test", artist="A", chart_author="C",
        preview_start_ms=0, preview_end_ms=1000,
        midi_path=Path("x.mid"), json_path=Path("x.json"), cover_path=Path("x.png"),
    )
    total_ticks = int(total_ms * 96 / 500)
    tm = TempoMap(ticks_per_beat=96, tempo_events=[(0, 500000)], total_ticks=total_ticks)
    return SongPackage(meta=meta, tempo_map=tm, music_notes=(), chart_notes=tuple(notes),
                       bpm=120.0, breaks=tuple(breaks))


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
    early = CONFIG.JUDGE.TOO_EARLY_IGNORE_MS + 20   # 早于忽略阈值
    fpga.advance(1000 - early)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(1000 - early))
    sess.tick()
    assert sess.pure == 0 and sess.lost == 0 and sess.far == 0


def test_autoplay_jitter_play_b_full_run():
    """模拟人（±(IGNORE+20)ms）：全曲跑完，P/F/L 混合且总和=判定单元数；掉血不提前结束。"""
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
    assert sess.health.value < CONFIG.JUDGE.START_HEALTH      # 明显掉血，但一曲打完不提前结束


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
    assert sess.music.cursor >= 0
    # 推进过整个事件表：游标走完，无音频发送
    total = len(sess.audio_events)
    for _ in range(0, int(pkg.total_ms) + 8000, 10):
        fpga.advance(10)
        sess.tick()
        if sess.state == GameSession.ENDED:
            break
    assert sess.music.cursor == total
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


# ---- 暂停 ----

def test_k5_hold_requests_pause():
    sess, fpga, _ = new_session([ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(5000))])
    fpga.inject_input(Key.K5, InputType.DOWN, game_tick=T(100))
    fpga.advance(100)
    fpga.advance(CONFIG.TIMING.PAUSE_HOLD_MS + 100)
    sess.tick()
    assert sess.pause_requested
    assert sess.pause_request_tick == fpga.game_tick  # 暂停触发于当前 FPGA 时间
    # UP 后再无触发
    sess.pause_requested = False
    fpga.inject_input(Key.K5, InputType.UP)
    fpga.advance(600)
    sess.tick()
    assert not sess.pause_requested


def test_k5_short_press_no_pause():
    sess, fpga, _ = new_session([ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(5000))])
    fpga.inject_input(Key.K5, InputType.DOWN, game_tick=T(100))
    fpga.advance(CONFIG.TIMING.PAUSE_HOLD_MS - 100)
    sess.tick()
    assert not sess.pause_requested


def test_pause_judges_held_long_tail():
    """暂停瞬间仍在 HOLDING 的长键：以暂停时刻判定 Tail。"""
    sess, fpga, _ = new_session([ChartNote(note_id=0, lane=1, type=NoteType.LONG,
                                           head_time=T(1000), tail_time=T(2600))])
    fpga.advance(1000)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(1000))
    sess.tick()
    assert sess.pure == 1  # Head
    assert sess.matcher.active_tail(1) is not None
    # K5 按住 PAUSE_HOLD_MS -> 暂停触发于 tail 时刻
    fpga.advance(1400)
    fpga.inject_input(Key.K5, InputType.DOWN)          # game_tick=T(2400)
    fpga.advance(CONFIG.TIMING.PAUSE_HOLD_MS)
    sess.tick()
    assert sess.pause_requested
    sess.pause(sess.pause_request_tick)                # T(2600)
    assert sess.matcher.active_tail(1) is None
    assert sess.pure == 2                              # Tail PURE
    assert sess.state == GameSession.PAUSE


def test_resume_requires_release_before_new_down():
    """暂停前按住的键：恢复后必须先释放，再产生新的 DOWN。"""
    sess, fpga, _ = new_session([
        ChartNote(note_id=0, lane=1, type=NoteType.LONG, head_time=T(1000), tail_time=T(2600)),
        ChartNote(note_id=1, lane=1, type=NoteType.SINGLE, head_time=T(2800)),
    ])
    fpga.advance(1000)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(1000))
    sess.tick()
    # K5 长按暂停（tail 判定 PURE：暂停时刻 = tail 时刻）
    fpga.advance(1400)
    fpga.inject_input(Key.K5, InputType.DOWN)
    fpga.advance(CONFIG.TIMING.PAUSE_HOLD_MS)
    sess.tick()
    sess.pause(sess.pause_request_tick)
    assert sess.pure == 2
    sess.resume()
    # 暂停期间仍按住 K1：恢复后第一个 K1 DOWN 视为遗留，不判定
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(2600))
    sess.tick()
    assert sess.pure == 2 and sess.far == 0 and sess.lost == 0
    # 释放后重新按下：正常判定（-100ms -> FAR 或 PURE，按窗口）
    fpga.inject_input(Key.K1, InputType.UP, game_tick=T(2700))
    sess.tick()
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(2800))
    sess.tick()
    assert sess.pure == 3
    assert sess.health.value == CONFIG.JUDGE.START_HEALTH + 3 * CONFIG.JUDGE.PURE_HEALTH


def test_pause_clears_audio_queue_and_resumes_after():
    """暂停停声：清空 FPGA 音频队列；恢复后从暂停时刻之后的事件继续发送。"""
    from content.models import MusicNote
    pkg = make_pkg([ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(60000))])
    # 手动塞入音乐事件（make_pkg 默认无音乐）
    music = [
        MusicNote(start_time=T(2000 * (i + 1)), end_time=T(2000 * (i + 1) + 500),
                  midi_note=60 + i, track_index=0, channel=1, source_index=i)
        for i in range(6)
    ]
    pkg = replace(pkg, music_notes=tuple(music))
    fpga = FakeFpgaLink()
    clock = GameClock()
    sess = GameSession(pkg, fpga, clock, start_delay_ms=0)
    sess.prepare()
    sess.start_playing()
    fpga.advance(100)
    sess.tick()
    assert fpga._audio_sent  # 已预发送 lookahead 事件
    sent_before = len(fpga._audio_sent)

    # 暂停 -> 音频队列被清空（停声），游标回退到暂停时刻之后
    pause_tick = fpga.game_tick
    sess.pause(pause_tick)
    assert fpga._audio_sent == []
    assert fpga._audio_horizon == 0
    assert sess.music.events[sess.music.cursor].target_time > pause_tick

    # 暂停期间不推进 -> 不发送任何音频事件
    assert fpga._audio_sent == []

    # 恢复后下一帧重新发送（下一个音符恢复发声）
    sess.resume()
    fpga.advance(10)
    sess.tick()
    assert len(fpga._audio_sent) > 0
    assert sent_before > 0



# ---- 前奏 / 中场休息 / 尾奏 ----


def test_intro_detected_when_first_key_beyond_4s():
    from content.models import BreakSpan
    from gameplay.game_session import replay_skip_ms
    from render.render_snapshot import BreakOverlayState  # noqa: F401
    # 第一个 key 在 5s -> 有前奏；前 4s 内有 key -> 无前奏
    notes = [ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(5000))]
    sess, fpga, _ = new_session(notes)
    assert sess.has_intro
    assert sess.intro_tick == T(5000)
    fpga.advance(2000)
    sess.tick()
    st = sess.overlay_state()
    assert st is not None and st.fade == "none"      # 淡入已完成
    assert st.remaining_tick == T(3000)
    fpga.advance(2400)                                # 剩 0.6s
    sess.tick()
    st = sess.overlay_state()
    assert st is not None and st.fade == "out"        # 剩 <=1s 触发淡出
    assert replay_skip_ms(make_pkg(notes)) == 2000    # 跳 2s，剩 3s

    notes4 = [ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(3500))]
    sess4, _, _ = new_session(notes4)
    assert not sess4.has_intro
    assert replay_skip_ms(make_pkg(notes4)) == 0


def test_break_overlay_state():
    from content.models import BreakSpan
    brk = BreakSpan(start_time=T(8000), end_time=T(12000), track_index=0, source_index=0)
    notes = [
        ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(5000)),
        ChartNote(note_id=1, lane=1, type=NoteType.SINGLE, head_time=T(14000)),
    ]
    sess, fpga, _ = new_session(notes)
    sess._breaks = [(T(8000), T(12000))]   # 直接注入休息区间
    fpga.advance(8500)
    sess.tick()
    st = sess.overlay_state()
    assert st is not None and st.fade == "in"          # 休息开始淡入
    assert st.total_tick == T(4000)
    fpga.advance(11500 - 8500)                          # 剩 0.5s
    sess.tick()
    st = sess.overlay_state()
    assert st is not None and st.fade == "out"
    fpga.advance(12500 - 11500)
    sess.tick()
    assert sess.overlay_state() is None                # 休息结束


def test_end_after_last_key_plus_1s_keeps_music():
    notes = [ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000))]
    fpga = FakeFpgaLink()
    clock = GameClock()
    sess = GameSession(make_pkg_full(notes, total_ms=8000), fpga, clock,
                       autoplay=True, start_delay_ms=0)
    sess.prepare()
    sess.start_playing()
    fpga.advance(1050)
    sess.tick()                          # 最后一个 key 已 PURE，开始 1s 等待
    assert sess.state == GameSession.PLAYING
    fpga.advance(1100)                   # 累计 2150：超过 1s
    sess.tick()
    assert sess.state == GameSession.ENDED
    assert fpga._running                 # 音乐流未停止（尾奏继续）


def test_replay_skip_jumps_to_intro_remaining_3s():
    from gameplay.game_session import replay_skip_ms
    notes = [ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(5000))]
    pkg = make_pkg_full(notes)
    skip = replay_skip_ms(pkg, start_delay_ms=0)
    assert skip == 2000
    fpga = FakeFpgaLink()
    clock = GameClock()
    sess = GameSession(pkg, fpga, clock, start_delay_ms=0, skip_ms=skip)
    assert sess.intro_tick == T(3000)          # 前奏还剩 3s
    assert sess.has_intro
    assert not sess.intro_fade_in              # REPLAY 遮盖直接显示（无淡入）
    sess.prepare()
    sess.start_playing()
    st = sess.overlay_state()
    assert st is not None and st.fade == "none"
    assert st.remaining_tick == T(3000)


def test_replay_skip_music_aligned_and_silent_until_start():
    """REPLAY 音乐只位移一次且准备期不发声：谱面与音乐同刻开始。"""
    from gameplay.game_session import replay_skip_ms
    # 第一 key 在 11s，delay 1s -> 判定线 12s；前奏 12s>4s，skip=9s
    notes = [ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(11000))]
    music = [
        # 跨界：skip 时仍在响（歌曲 7.5s 起、长 0.8s -> 剩 0.3s 从 0 续响）
        MusicNote(channel=1, midi_note=60, start_time=T(7500), end_time=T(8300),
                  start_tick=0, end_tick=0, track_index=0, source_index=0),
        # 恰在 skip 位置（歌曲 8s = skip-delay）-> 位移后 tick 0
        MusicNote(channel=1, midi_note=62, start_time=T(8000), end_time=T(8200),
                  start_tick=0, end_tick=0, track_index=0, source_index=1),
        # 歌曲 9s -> 位移后 1s
        MusicNote(channel=1, midi_note=64, start_time=T(9000), end_time=T(9200),
                  start_tick=0, end_tick=0, track_index=0, source_index=2),
        # 歌曲 12s -> 位移后 4s
        MusicNote(channel=1, midi_note=65, start_time=T(12000), end_time=T(12300),
                  start_tick=0, end_tick=0, track_index=0, source_index=3),
    ]
    meta = SongMeta(song_id="t", title="Test", artist="A", chart_author="C",
                    preview_start_ms=0, preview_end_ms=1000,
                    midi_path=Path("x.mid"), json_path=Path("x.json"),
                    cover_path=Path("x.png"))
    total_ticks = int(30000 * 96 / 500)
    tm = TempoMap(ticks_per_beat=96, tempo_events=[(0, 500000)], total_ticks=total_ticks)
    pkg = SongPackage(meta=meta, tempo_map=tm, music_notes=tuple(music),
                      chart_notes=tuple(notes), bpm=120.0)
    skip = replay_skip_ms(pkg, start_delay_ms=1000)
    assert skip == 9000

    fpga = FakeFpgaLink()
    clock = GameClock()
    sess = GameSession(pkg, fpga, clock, start_delay_ms=1000, skip_ms=skip)
    assert sess.intro_tick == T(3000)          # 谱面：第一 key 3s 后到判定线
    sess.prepare()

    # 音乐只位移一次（不再双重位移）
    by_note = {e.midi_note: e for e in sess.music.events}
    assert len(sess.music.events) == 4
    assert by_note[60].target_time == 0 and by_note[60].duration == T(300)
    assert by_note[62].target_time == 0
    assert by_note[64].target_time == T(1000)
    assert by_note[65].target_time == T(4000)

    # PREPARE 期间不发声（tick=0 事件被挡，整批延后到开局）
    assert fpga._audio_sent == []
    sess.start_playing()
    assert [e.midi_note for e in fpga._audio_sent] == [60, 62, 64]  # ≤3s 已下发
    assert fpga._audio_sent[0].duration == T(300)
    # 开局后随 tick 推进，4s 事件按 lookahead 补发
    fpga.advance(1100)
    sess.tick()
    assert any(e.midi_note == 65 for e in fpga._audio_sent)


def test_result_accuracy_pure_over_total():
    """结果准确率 = PURE / 已判定 key（FAR 不算分）。"""
    from gameplay.result import build_result, compute_accuracy
    r = build_result(song_id="x", score=800, grade=Grade.A, status=Status.F,
                     pure=9, far=1, lost=0, max_combo=10,
                     health_history=((0, 70),), completed_at="t")
    assert r.accuracy == 90.0                    # 9/10，FAR 不计分
    assert compute_accuracy(97, 100) == 97.0
    assert compute_accuracy(980, 1000) == 98.0


def test_grade_by_accuracy_and_fail_forces_d():
    """等级按准确率；血条归零失败强制 D。"""
    notes = [ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000))]
    fpga = FakeFpgaLink()
    clock = GameClock()
    sess = GameSession(make_pkg_full(notes, total_ms=8000), fpga, clock,
                       autoplay=True, start_delay_ms=0)
    sess.prepare()
    sess.start_playing()
    fpga.advance(1050)
    sess.tick()                                  # 全 PURE
    result = sess.finish("t")
    assert result.accuracy == 100.0
    assert result.grade is Grade.S               # 准确率 100% -> S

    sess.health.value = 0                        # 模拟血条归零
    failed = sess.finish("t")
    assert failed.status is Status.L
    assert failed.grade is Grade.D               # 失败强制 D
    assert failed.accuracy == 100.0              # 准确率本身不受影响


def test_snapshot_accuracy_display_floors():
    """HUD 实时准确率：首个判定前 100%；显示向下取整（33.3 -> 33）。"""
    notes = [
        ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000)),
        ChartNote(note_id=1, lane=2, type=NoteType.SINGLE, head_time=T(2000)),
        ChartNote(note_id=2, lane=3, type=NoteType.SINGLE, head_time=T(3000)),
    ]
    sess, fpga, _ = new_session(notes)
    snap = sess.snapshot()
    assert snap.accuracy == 100       # 首个判定前显示 100%
    assert snap.grade is Grade.S      # 开局默认准确率 100% -> S
    fpga.advance(1000)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(1000))
    sess.tick()                                  # 1 PURE
    fpga.advance(2400)                           # K2/K3 超窗自动 LOST
    sess.tick()
    assert sess.pure == 1 and sess.lost == 2
    snap = sess.snapshot()
    assert snap.accuracy == 33                   # 1/3 = 33.3 -> 33


def test_accuracy_history_sampling_and_fail_drop():
    """结算曲线数据：每秒采样准确率（向下取整）；失败瞬间归 0。"""
    notes = [
        ChartNote(note_id=0, lane=1, type=NoteType.SINGLE, head_time=T(1000)),
        ChartNote(note_id=1, lane=2, type=NoteType.SINGLE, head_time=T(2000)),
        ChartNote(note_id=2, lane=3, type=NoteType.SINGLE, head_time=T(3000)),
    ]
    sess, fpga, _ = new_session(notes)
    fpga.advance(1000)
    fpga.inject_input(Key.K1, InputType.DOWN, game_tick=T(1000))
    sess.tick()                                  # 1 PURE（第 1 秒采样 100）
    assert sess.accuracy_history[-1] == (1, 100)
    fpga.advance(3400)                           # 到 4.4s：K2/K3 超窗自动 LOST
    sess.tick()
    assert sess.judged_count == 3 and sess.pure == 1
    assert sess.accuracy_history[-1] == (4, 33)  # 1/3 = 33.3 -> 33（向下取整）

    # 失败：准确率在失败时刻瞬间归 0
    sess.health.value = 0
    result = sess.finish("t")
    assert result.status is Status.L
    assert result.accuracy_history[-1] == (4, 0)
    # 完整结束时曲线数据不为 0 追加点
    sess.health.value = CONFIG.JUDGE.START_HEALTH
    ok_result = sess.finish("t2")
    assert ok_result.accuracy_history[-1][1] == 33
