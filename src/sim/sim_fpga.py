"""模拟 FPGA：用 time.monotonic() 驱动 game_tick，键盘输入来自 pygame 事件队列。

与真实 FPGA 的对齐点：
- game_tick 单位为 CONFIG.TIMING.TICKS_PER_SEC（100 μs），与硬件时间戳同量纲；
- start_game 清零、pause 冻结、resume 续走、stop 停止保值，语义与固件一致；
- 输入事件在取走的那一刻打上当前 game_tick，延迟 = 主循环轮询间隔（默认 2ms）；
- audio_horizon 取“仍在等待或仍在发声的事件的最晚结束时刻”，
  供各音乐播放器的前瞻调度（low/high water）使用。

低延迟要点：
- poll() 内部每次都排空 pygame 事件队列，因此轮询越密输入越准；
- 不带任何 sleep 或阻塞调用，全部时间由一个单调时钟换算。
"""
from __future__ import annotations

import time
from typing import Dict, List, Optional

from config import CONFIG
from content.models import InputEvent, InputType, Key
from hardware.fpga_events import FpgaStatus
from hardware.fpga_link import FpgaLink

_KEY_BY_NAME = {
    "K1": Key.K1,
    "K2": Key.K2,
    "K3": Key.K3,
    "K4": Key.K4,
    "K5": Key.K5,
}


def _key_code(name: str) -> Optional[int]:
    """把配置里的按键名（"d" / "escape" / "space"）换成 pygame 键值。"""
    import pygame

    name = str(name).strip()
    if not name:
        return None
    try:
        return pygame.key.key_code(name)
    except Exception:      # noqa: BLE001  旧版本 pygame 无 key_code
        pass
    return getattr(pygame, "K_" + name.upper(), None)


def build_keymap() -> Dict[int, Key]:
    """读取 CONFIG.SIM 的绑键，返回 {pygame 键值: Key}。"""
    pairs = (
        (Key.K1, CONFIG.SIM.KEY_K1),
        (Key.K2, CONFIG.SIM.KEY_K2),
        (Key.K3, CONFIG.SIM.KEY_K3),
        (Key.K4, CONFIG.SIM.KEY_K4),
        (Key.K5, CONFIG.SIM.KEY_K5),
    )
    mapping: Dict[int, Key] = {}
    for key, name in pairs:
        code = _key_code(name)
        if code is not None:
            mapping[code] = key
    return mapping


class RealtimeFpgaLink(FpgaLink):
    """模拟 FPGA：真实时间驱动的计时器 + pygame 键盘输入。"""

    def __init__(self, audio=None) -> None:
        self.audio = audio
        self.quit_requested = False
        self.sleep_s = max(0.0, CONFIG.SIM.POLL_INTERVAL_MS / 1000.0)
        self._tps = CONFIG.TIMING.TICKS_PER_SEC
        self._sys_t0 = time.monotonic()
        self._game_t0: Optional[float] = None       # None = 计时器停止
        self._game_frozen = 0                        # 停止时保留的 tick
        self._events: List[InputEvent] = []
        self._seq = 0
        self._keymap: Dict[int, Key] = {}

    # ---- 供 app 调用 ----

    def bind_keys(self) -> None:
        """在 pygame.display.init() 之后调用（部分平台需要显示子系统）。"""
        self._keymap = build_keymap()

    # ---- 时间换算 ----

    def _game_tick(self) -> int:
        if self._game_t0 is None:
            return self._game_frozen
        return int((time.monotonic() - self._game_t0) * self._tps)

    def _system_tick(self) -> int:
        return int((time.monotonic() - self._sys_t0) * self._tps)

    # ---- FpgaLink 接口 ----

    def ping(self) -> bool:
        return True

    def sync_time(self) -> int:
        return self._system_tick()

    def reset(self) -> None:
        self._game_t0 = None
        self._game_frozen = 0
        if self.audio is not None:
            self.audio.clear()

    def prepare_game(self) -> None:
        self.reset()

    def start_game(self) -> None:
        self._game_frozen = 0
        self._game_t0 = time.monotonic()
        if self.audio is not None:
            self.audio.clear()          # 计时器归零后旧的 target 已失去意义

    def pause_game(self) -> None:
        self._game_frozen = self._game_tick()
        self._game_t0 = None

    def resume_game(self) -> None:
        if self._game_t0 is None:
            self._game_t0 = time.monotonic() - self._game_frozen / float(self._tps)

    def stop_game(self) -> None:
        self._game_frozen = self._game_tick()
        self._game_t0 = None

    def send_audio_events(self, events) -> None:
        if self.audio is not None:
            self.audio.schedule(events)

    def clear_audio(self) -> None:
        if self.audio is not None:
            self.audio.clear()

    def poll(self) -> tuple[List[InputEvent], FpgaStatus]:
        self._pump_events()
        now = self._game_tick()
        if self.audio is not None:
            self.audio.update(now)      # 起振/停止到期的音符（每帧多次调用，代价极低）
        events = self._events
        self._events = []               # 换新列表，避免调用方持有后被后续 append 污染
        status = FpgaStatus(
            system_tick=self._system_tick(),
            game_tick=now,
            audio_horizon=self.audio.horizon(now) if self.audio is not None else now,
            audio_depth=self.audio.depth() if self.audio is not None else 0,
        )
        return events, status

    def close(self) -> None:
        if self.audio is not None:
            self.audio.close()
        try:
            from sim.app import shutdown_sim_backend

            shutdown_sim_backend()
        except Exception:      # noqa: BLE001
            pass
        try:
            import pygame

            pygame.quit()
        except Exception:      # noqa: BLE001
            pass

    # ---- 内部 ----

    def _pump_events(self) -> None:
        """排空 pygame 事件队列，把按键边沿转成带时间戳的 InputEvent。"""
        try:
            import pygame

            raw = pygame.event.get()
        except Exception:      # noqa: BLE001  显示子系统已关闭
            return
        if not raw:
            return
        now = self._game_tick()
        sys_now = self._system_tick()
        for ev in raw:
            if ev.type == pygame.QUIT:
                self.quit_requested = True
                continue
            key = self._keymap.get(getattr(ev, "key", None))
            if key is None:
                continue
            if ev.type == pygame.KEYDOWN:
                kind = InputType.DOWN
            elif ev.type == pygame.KEYUP:
                kind = InputType.UP
            else:
                continue
            self._seq += 1
            self._events.append(InputEvent(
                key=key, type=kind, game_tick=now,
                sequence=self._seq, system_tick=sys_now,
            ))
