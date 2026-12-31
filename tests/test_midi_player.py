"""`-playMusic`：MIDI 查找优先级、音高偏移语义、单遍播放器与命令行校验。"""
import sys
from pathlib import Path

import mido
import pytest

from audio.midi_player import (
    OneShotMusicPlayer, PlayMusicError, build_plan, normalize_pitch_spec,
    pitch_shift_for, resolve_target, strip_quotes,
)
from config import CONFIG, ms_to_tick
from content.models import AudioEvent
from hardware.fpga_link import FakeFpgaLink

ROOT = Path(__file__).resolve().parent.parent


def _write_midi(path: Path, tracks) -> None:
    """tracks = [(轨道名, 音高), ...]，每条轨一个全音符。"""
    mid = mido.MidiFile(ticks_per_beat=96)
    for name, note in tracks:
        track = mido.MidiTrack()
        track.append(mido.MetaMessage("track_name", name=name, time=0))
        track.append(mido.Message("note_on", note=note, velocity=64, time=0))
        track.append(mido.Message("note_off", note=note, velocity=0, time=96))
        mid.tracks.append(track)
    path.parent.mkdir(parents=True, exist_ok=True)
    mid.save(str(path))


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    song_dir = tmp_path / "song"
    mid_dir = tmp_path / "mid"
    song_dir.mkdir()
    mid_dir.mkdir()
    monkeypatch.setattr(CONFIG.PATHS, "SONG_DIR", song_dir)
    monkeypatch.setattr(CONFIG.PATHS, "MID_DIR", mid_dir)
    return song_dir, mid_dir


# ---- 查找优先级 ----

def test_resolve_prefers_song_over_mid(dirs):
    song_dir, mid_dir = dirs
    _write_midi(mid_dir / "dup.mid", [("Piano", 60)])
    target = resolve_target("dup")
    assert target.is_song is False
    assert target.path == mid_dir / "dup.mid"

    _write_midi(song_dir / "dup" / "dup.mid", [("3x Osc 1", 60)])
    target = resolve_target("dup")
    assert target.is_song is True
    assert target.path == song_dir / "dup" / "dup.mid"


def test_resolve_accepts_mid_suffix_and_case(dirs):
    _song_dir, mid_dir = dirs
    _write_midi(mid_dir / "ToTheMilkyWay.mid", [("Piano", 60)])
    assert resolve_target("ToTheMilkyWay.mid").path.name == "ToTheMilkyWay.mid"
    assert resolve_target("tothemilkyway").path.name == "ToTheMilkyWay.mid"


def test_resolve_missing_raises(dirs):
    with pytest.raises(PlayMusicError):
        resolve_target("noSuchSong")


# ---- 带引号 / 带空格的名称 ----

def test_strip_quotes():
    assert strip_quotes('"My Song"') == "My Song"
    assert strip_quotes("'My Song'") == "My Song"
    assert strip_quotes("\u201c我的歌\u201d") == "我的歌"
    assert strip_quotes("  plain  ") == "plain"
    assert strip_quotes('"unbalanced') == '"unbalanced'


def test_resolve_name_with_spaces(dirs):
    _song_dir, mid_dir = dirs
    _write_midi(mid_dir / "My Song.mid", [("Piano", 60)])
    # 参数里带引号（如 shell 未剥离）也能找到
    assert resolve_target('"My Song"').path.name == "My Song.mid"
    assert resolve_target("My Song").path.name == "My Song.mid"
    assert resolve_target('My Song.mid'.strip('"')) is not None


def test_resolve_song_dir_with_spaces(dirs):
    song_dir, _mid_dir = dirs
    _write_midi(song_dir / "My Song" / "My Song.mid", [("3x Osc 1", 60)])
    target = resolve_target('"My Song"')
    assert target.is_song is True
    assert target.path.parent.name == "My Song"


# ---- 音高偏移 ----

@pytest.mark.parametrize("spec,is_song,expected", [
    (None, True, CONFIG.MIDI.OCTAVE_SHIFT),   # 关卡曲目：标准 FL 补偿
    (None, False, 0),                         # mid 目录：默认不偏移
    ("fl", False, CONFIG.MIDI.OCTAVE_SHIFT),
    ("fl", True, CONFIG.MIDI.OCTAVE_SHIFT),
    ("+12", False, 12),
    ("-12", False, -12),
    ("+12", True, 12),                        # 显式数字覆盖默认规则
])
def test_pitch_shift_for(spec, is_song, expected):
    assert pitch_shift_for(spec, is_song) == expected


def test_normalize_pitch_spec():
    assert normalize_pitch_spec("FL") == "fl"
    assert normalize_pitch_spec(" +12 ") == "+12"
    for bad in ("", "up", "f"):
        with pytest.raises(PlayMusicError):
            normalize_pitch_spec(bad)


# ---- 事件表 ----

def test_song_plan_keeps_music_tracks_only(dirs):
    song_dir, _mid_dir = dirs
    _write_midi(song_dir / "songA" / "songA.mid", [
        ("3x Osc 1", 60),     # FL 通道 1：音乐轨
        ("FL Keys 10", 12),   # FL 通道 10：谱面轨，不该出声
    ])
    plan = build_plan(resolve_target("songA"))
    assert plan.pitch_shift == CONFIG.MIDI.OCTAVE_SHIFT
    assert [e.midi_note for e in plan.events] == [60 + CONFIG.MIDI.OCTAVE_SHIFT]


def test_mid_plan_plays_all_tracks_without_shift(dirs):
    _song_dir, mid_dir = dirs
    _write_midi(mid_dir / "anyMid.mid", [("Lead", 60), ("FL Keys 10", 12)])
    plan = build_plan(resolve_target("anyMid"))
    assert plan.pitch_shift == 0
    assert sorted(e.midi_note for e in plan.events) == [12, 60]

    shifted = build_plan(resolve_target("anyMid"), "fl")
    assert shifted.pitch_shift == CONFIG.MIDI.OCTAVE_SHIFT
    assert sorted(e.midi_note for e in shifted.events) == [24, 72]


# ---- 播放器 ----

def _ev(target_ms, dur_ms=100, voice=0, note=60, seq=0):
    return AudioEvent(target_time=ms_to_tick(target_ms), voice_id=voice,
                      midi_note=note, duration=ms_to_tick(dur_ms), sequence=seq)


def test_one_shot_player_sends_everything_then_finishes():
    fpga = FakeFpgaLink()
    player = OneShotMusicPlayer(fpga)
    player.start([_ev(100, seq=0, note=60), _ev(3000, seq=1, voice=1, note=62)],
                 total_tick=ms_to_tick(3000))
    assert fpga._running            # start() 让 game_tick 从 0 起走

    fpga.advance(1000)
    assert player.update(fpga.poll()[1]) is False     # 未到结尾
    done = False
    for _ in range(60):
        fpga.advance(100)
        done = player.update(fpga.poll()[1])
        if done:
            break
    assert done
    assert [e.midi_note for e in fpga._audio_sent] == [60, 62]


def test_one_shot_player_stop_resets_outputs():
    fpga = FakeFpgaLink()
    player = OneShotMusicPlayer(fpga)
    player.start([_ev(0)], total_tick=ms_to_tick(1000))
    player.update(fpga.poll()[1])
    player.stop()
    assert fpga._running is False
    assert fpga._audio_sent == []


# ---- 命令行参数 ----

def _main_module():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import main
    return main


def test_parse_play_music_args_ok():
    main = _main_module()
    assert main.parse_play_music_args(["-playMusic", "testSong"]) == ("testSong", None, False)
    assert main.parse_play_music_args(
        ["-playMusic", "ToTheMilkyWay", "-pitch", "fl"]) == ("ToTheMilkyWay", "fl", False)
    assert main.parse_play_music_args(
        ["-playMusic", "testSong", "-pitch", "-12"]) == ("testSong", "-12", False)
    assert main.parse_play_music_args(
        ["-pitch", "+12", "-playMusic", "testSong"]) == ("testSong", "+12", False)
    assert main.parse_play_music_args(
        ["-playMusic", "testSong", "-loop"]) == ("testSong", None, True)
    assert main.parse_play_music_args(
        ["-playMusic", "testSong", "-loop", "-pitch", "fl"]) == ("testSong", "fl", True)
    # 名称带引号（shell 未剥离时直接进 argv）应被剥掉
    assert main.parse_play_music_args(
        ["-playMusic", '"My Song"']) == ("My Song", None, False)
    assert main.parse_play_music_args(
        ["-playMusic", '"My Song"', "-pitch", "fl"]) == ("My Song", "fl", False)


@pytest.mark.parametrize("argv", [
    ["-playMusic"],                       # 缺文件名
    ["-playMusic", "-pitch", "+12"],      # 文件名位置给了参数
    ["-playMusic", "testSong", "-pitch"],  # -pitch 缺偏移
    ["-playMusic", "testSong", "-S"],     # 不允许与其他参数同用
    ["-playMusic", "testSong", "-play", "A"],
    ["-pitch", "+12"],                    # 只有 -pitch
    ["-loop"],                            # 只有 -loop
    ["-playMusic", "My", "Song"],         # 空格未加引号，会被拆成两个参数
])
def test_parse_play_music_args_rejects(argv):
    main = _main_module()
    with pytest.raises(PlayMusicError):
        main.parse_play_music_args(argv)


def test_loop_restarts_playback():
    """循环播放：一首播完后重新 start，事件会再被下发一遍。"""
    fpga = FakeFpgaLink()
    player = OneShotMusicPlayer(fpga)
    events = [_ev(0, seq=0)]
    total = ms_to_tick(1000)

    player.start(events, total)
    assert player.update(fpga.poll()[1]) is False
    fpga.advance(3000)
    assert player.update(fpga.poll()[1]) is True          # 第一遍结束
    assert len(fpga._audio_sent) == 1

    player.start(events, total)                            # 循环重播
    assert fpga.game_tick == 0                             # game_tick 归零
    assert fpga._audio_sent == []                          # 队列已清空
    assert player.update(fpga.poll()[1]) is False
    assert [e.midi_note for e in fpga._audio_sent] == [60]  # 首事件重新下发
