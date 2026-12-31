"""组装模拟后端：音频合成 + pygame 显示 + 实时 FpgaLink。

初始化顺序有要求：
1. 先 mixer.pre_init / mixer.init —— 必须在任何 pygame.init() 之前设定缓冲，
   否则会拿到默认的大缓冲（延迟高）。
2. 再 pygame.display.init + set_mode —— 事件队列依赖显示子系统。
3. 最后绑定键盘映射。
"""
from __future__ import annotations

import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

from sim.sim_audio import SquareWaveSynth      # noqa: E402
from sim.sim_display import PygameDisplay      # noqa: E402
from sim.sim_fpga import RealtimeFpgaLink      # noqa: E402


class _WinTimerResolution:
    """Windows 下把系统定时器精度提到 1ms。

    否则 time.sleep(0.002) 实际会睡 4~15ms，主循环频率被拉低，
    输入延迟随之变大。非 Windows 平台为空操作。
    """

    def __init__(self) -> None:
        self._active = False

    def raise_(self) -> None:
        try:
            import ctypes

            if ctypes.windll.winmm.timeBeginPeriod(1) == 0:   # type: ignore[attr-defined]
                self._active = True
        except Exception:      # noqa: BLE001  非 Windows 或无 winmm
            pass

    def restore(self) -> None:
        if not self._active:
            return
        try:
            import ctypes

            ctypes.windll.winmm.timeEndPeriod(1)   # type: ignore[attr-defined]
        except Exception:      # noqa: BLE001
            pass
        self._active = False


_TIMER = _WinTimerResolution()


def create_sim_backend():
    """返回 (fpga, display)；音频不可用时自动静音，仍可正常游玩。"""
    _TIMER.raise_()             # 先提精度，后面 sleep 才能真的睡 2ms

    audio = SquareWaveSynth()
    audio.init()                # 先定 mixer 缓冲

    display = PygameDisplay()
    display.init()

    fpga = RealtimeFpgaLink(audio)
    fpga.bind_keys()            # 显示子系统就绪后再解析键名
    return fpga, display


def create_sim_audio_link():
    """只开音频与时钟，不开窗口（`-playMusic -simulate` 的桌面试听用）。"""
    _TIMER.raise_()

    audio = SquareWaveSynth()
    audio.init()

    return RealtimeFpgaLink(audio)


def shutdown_sim_backend() -> None:
    _TIMER.restore()
