"""桌面模拟后端（src/sim）的时间语义与键位映射。

只测不依赖窗口/声卡的部分：计时器语义、键位解析、无音频时的 audio_horizon。
"""
import os

import pytest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

pygame = pytest.importorskip("pygame")

import time      # noqa: E402
import array     # noqa: E402

from config import CONFIG, ms_to_tick      # noqa: E402
from content.models import Key             # noqa: E402
from sim.sim_audio import SquareWaveSynth  # noqa: E402
from sim.sim_fpga import RealtimeFpgaLink, build_keymap   # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _pygame_ready():
    pygame.init()          # 键名解析与事件队列需要初始化后的 pygame
    yield
    pygame.quit()


def test_build_keymap_follows_config():
    mapping = build_keymap()

    assert mapping[pygame.key.key_code(CONFIG.SIM.KEY_K1)] is Key.K1
    assert mapping[pygame.key.key_code(CONFIG.SIM.KEY_K2)] is Key.K2
    assert mapping[pygame.key.key_code(CONFIG.SIM.KEY_K3)] is Key.K3
    assert mapping[pygame.key.key_code(CONFIG.SIM.KEY_K4)] is Key.K4
    assert mapping[pygame.key.key_code(CONFIG.SIM.KEY_K5)] is Key.K5
    assert len(mapping) == 5


def test_game_tick_pause_resume_keeps_time():
    link = RealtimeFpgaLink()
    link.start_game()
    time.sleep(0.05)
    assert link.poll()[1].game_tick >= ms_to_tick(40)

    link.pause_game()
    frozen = link.poll()[1].game_tick
    time.sleep(0.03)
    assert link.poll()[1].game_tick == frozen      # 暂停期间计时器冻结

    link.resume_game()
    time.sleep(0.03)
    assert link.poll()[1].game_tick >= frozen + ms_to_tick(20)   # 从冻结处继续，不跳变

    link.stop_game()
    stopped = link.poll()[1].game_tick
    time.sleep(0.02)
    assert link.poll()[1].game_tick == stopped     # 停止后保值


def test_horizon_without_audio_tracks_game_tick():
    link = RealtimeFpgaLink()
    status = link.poll()[1]
    assert status.audio_horizon == status.game_tick

    link.start_game()
    time.sleep(0.02)
    status = link.poll()[1]
    assert status.audio_horizon == status.game_tick
    assert status.audio_depth == 0


def test_square_wave_pitch_matches_device_format():
    """缓冲必须按 mixer 实际声道数交织，否则时长减半、音高高一个八度。"""
    synth = SquareWaveSynth()
    synth.init()
    if not synth.enabled:
        pytest.skip("no audio device")
    try:
        rate, out_ch = synth.device_info
        sound = synth._sound_for(69)          # A4 = 440 Hz
        raw = sound.get_raw()
    finally:
        synth.close()

    samples = array.array("h")
    samples.frombytes(raw)
    frames = len(samples) // out_ch
    assert abs(frames / rate - CONFIG.SIM.AUDIO_NOTE_LEN_S) < 0.02   # 时长对得上

    left = samples[0::out_ch]
    flips = sum(1 for i in range(1, len(left)) if (left[i - 1] < 0) != (left[i] < 0))
    measured = flips / 2.0 / (len(left) / rate)
    assert abs(measured - 440.0) < 5.0
