"""独立 MIDI 播放器（`-playMusic`）：只下发音频事件，不进入关卡流程。

查找顺序：
1) `song/<name>/<name>.mid` —— 关卡曲目：按关卡音乐的规则只取音乐轨道
   （FL 通道 1~5），并施加标准的 FL 八度补偿；
2) `mid/<name>.mid` —— 独立 MIDI：默认播放全部轨道且不做音高偏移，
   加 `-pitch fl` 时才按 FL 规则补偿。

播放复用关卡音乐的同一套前瞻调度（AudioScheduler），时间基准是 FPGA 的 game_tick，
因此树莓派与桌面模拟（`-simulate`）走的是同一条路径。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from config import CONFIG, ms_to_tick
from content.midi_parser import parse_midi, parse_midi_full
from content.models import AudioEvent
from audio.audio_scheduler import AudioScheduler
from audio.voice_allocator import allocate_voices
from hardware.fpga_events import FpgaStatus
from hardware.fpga_link import FpgaLink

PITCH_SPEC_FL = "fl"
TAIL_MS = 1000          # 末音符结束后多等一点，让最后一个音自然收尾

# 允许被两端引号包住的名称（shell 已剥离的不会走到这里，这里兜的是
# 直接传 argv、批处理、快捷方式等把引号一起带进来的场景）
_QUOTE_PAIRS = (
    ('"', '"'),
    ("'", "'"),
    ("\u201c", "\u201d"),   # “ ”
    ("\u2018", "\u2019"),   # ‘ ’
    ("\uff02", "\uff02"),   # ＂
)


def strip_quotes(text: str) -> str:
    """去掉首尾成对的引号（不配对时原样返回）。"""
    s = text.strip()
    if len(s) >= 2:
        for left, right in _QUOTE_PAIRS:
            if s[0] == left and s[-1] == right:
                return s[1:-1].strip()
    return s


class PlayMusicError(ValueError):
    """参数或文件解析失败（main 捕获后打印提示并退出）。"""


@dataclass(frozen=True)
class PlayTarget:
    name: str
    path: Path
    is_song: bool


@dataclass(frozen=True)
class PlayPlan:
    target: PlayTarget
    pitch_shift: int
    events: List[AudioEvent]
    total_tick: int
    note_count: int


# ---- 参数 ----

def normalize_pitch_spec(spec: str) -> str:
    """校验 `-pitch` 的取值：`fl` 或整数（+12 / -12 / 12）。"""
    s = spec.strip()
    if not s:
        raise PlayMusicError("-pitch 后面必须给出音高偏移（例如 +12、-12 或 fl）")
    if s.lower() == PITCH_SPEC_FL:
        return PITCH_SPEC_FL
    try:
        int(s, 10)
    except ValueError:
        raise PlayMusicError(
            f"-pitch 取值无效：{spec}（应为 fl 或整数，例如 +12、-12）") from None
    return s


def pitch_shift_for(spec: Optional[str], is_song: bool) -> int:
    """把 `-pitch` 规格换算为实际音高偏移（半音）。

    关卡曲目默认使用标准 FL 补偿；`mid/` 下的文件默认不偏移。
    显式给 `fl` 一律用标准补偿，给数字则用该数字覆盖。
    """
    standard = CONFIG.MIDI.OCTAVE_SHIFT
    if spec is None:
        return standard if is_song else 0
    if spec == PITCH_SPEC_FL:
        return standard
    return int(spec, 10)


# ---- 文件定位 ----

def _find_subdir(parent: Path, name: str) -> Optional[Path]:
    """在 parent 下按名字（忽略大小写）找一个子目录。"""
    if not parent.is_dir():
        return None
    low = name.lower()
    for d in sorted(parent.iterdir()):
        if d.is_dir() and d.name.lower() == low:
            return d
    return None


def _find_midi(directory: Path, stem: str) -> Optional[Path]:
    """在 directory 下按文件名（忽略大小写）找 `<stem>.mid`。"""
    if not directory.is_dir():
        return None
    want = f"{stem}.mid".lower()
    for f in sorted(directory.iterdir()):
        if f.is_file() and f.name.lower() == want:
            return f
    return None


def resolve_target(name: str) -> PlayTarget:
    """定位 MIDI：先 song/（关卡曲目），再 mid/（独立 MIDI）。

    名称两端允许带引号（含空格的名称在 shell 里需要双引号），这里统一剥离。
    """
    raw = strip_quotes(name)
    if not raw:
        raise PlayMusicError("-playMusic 后面必须给出文件名称")
    stem = raw[:-4] if raw.lower().endswith(".mid") else raw
    stem = stem.strip()

    song_dir = CONFIG.PATHS.SONG_DIR
    song_pkg = _find_subdir(song_dir, stem)
    if song_pkg is not None:
        midi = _find_midi(song_pkg, song_pkg.name) or _find_midi(song_pkg, stem)
        if midi is not None:
            return PlayTarget(name=song_pkg.name, path=midi, is_song=True)

    midi = _find_midi(CONFIG.PATHS.MID_DIR, stem)
    if midi is not None:
        return PlayTarget(name=midi.stem, path=midi, is_song=False)

    raise PlayMusicError(
        f"找不到 MIDI：{raw}（已查找 song/{stem}/{stem}.mid 与 mid/{stem}.mid）")


# ---- 事件表 ----

def build_plan(target: PlayTarget, pitch_spec: Optional[str] = None) -> PlayPlan:
    """解析 MIDI 并做声部分配，得到可直接下发的音频事件表。"""
    shift = pitch_shift_for(pitch_spec, target.is_song)
    if target.is_song:
        parsed = parse_midi(target.path, octave_shift=shift)
        notes = parsed.music_notes
        total_ms = parsed.tempo_map.total_ms
    else:
        tempo_map, notes = parse_midi_full(target.path, octave_shift=shift)
        total_ms = tempo_map.total_ms
    events = allocate_voices(list(notes))
    events.sort(key=lambda e: (e.target_time, e.sequence))
    return PlayPlan(
        target=target,
        pitch_shift=shift,
        events=events,
        total_tick=ms_to_tick(total_ms),
        note_count=len(notes),
    )


# ---- 播放 ----

class OneShotMusicPlayer:
    """单遍播放一份事件表（不循环、不做判定），播完由 update 返回 True。"""

    def __init__(self, fpga_link: FpgaLink) -> None:
        self.fpga = fpga_link
        self.scheduler: Optional[AudioScheduler] = None
        self.end_tick = 0
        self.active = False

    def start(self, events: List[AudioEvent], total_tick: int,
              tail_ms: int = TAIL_MS) -> None:
        self.scheduler = AudioScheduler(self.fpga, list(events))
        last_end = max((e.target_time + e.duration for e in events), default=0)
        self.end_tick = max(total_tick, last_end) + ms_to_tick(tail_ms)
        self.fpga.clear_audio()
        self.fpga.start_game()       # game_tick 从 0 起，作为播放时间基准
        self.active = True

    def update(self, status: FpgaStatus) -> bool:
        """推进一帧；返回 True 表示已经播完。"""
        if not self.active or self.scheduler is None:
            return True
        now = status.game_tick
        self.scheduler.update(now, status)
        if self.scheduler.cursor >= len(self.scheduler.events) and now >= self.end_tick:
            self.active = False
            return True
        return False

    def stop(self) -> None:
        if not self.active:
            return
        self.active = False
        self.fpga.stop_game()
        self.fpga.clear_audio()
