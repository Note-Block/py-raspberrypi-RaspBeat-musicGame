"""主状态机：状态转移、屏幕创建与输入路由。"""
from __future__ import annotations

from typing import Any, Callable, Optional

from content.models import State
from .events import StateChange


class StateMachine:
    def __init__(self, ctx, app: Any) -> None:
        self.ctx = ctx
        self.app = app
        self.state = State.BOOT
        self.screen = None
        # 转移拦截钩子：返回 True 表示已接管（例如改为播放滑动门动画后再转移）
        self.on_transition_request: Optional[Callable[[State, dict], bool]] = None

    # ---- 转移 ----

    def transition(self, to_state: State, payload: Optional[dict] = None) -> None:
        if self.screen is not None:
            self.screen.exit()
        self.state = to_state
        self.screen = self._make_screen(to_state)
        self.app.on_transition(to_state, payload or {})
        self.screen.enter(**(payload or {}))

    def _make_screen(self, state: State):
        from render.screens import (
            exit_confirm, gameplay, loading, pause, result, song_select, title,
        )
        mapping = {
            State.BOOT: loading.LoadingScreen,
            State.LOADING: loading.LoadingScreen,
            State.TITLE: title.TitleScreen,
            State.SONG_SELECT: song_select.SongSelectScreen,
            State.GAME_PREPARE: gameplay.GameplayScreen,
            State.PLAYING: gameplay.GameplayScreen,
            State.PAUSE: pause.PauseScreen,
            State.RESULT: result.ResultScreen,
            State.EXIT_CONFIRM: exit_confirm.ExitConfirmScreen,
            State.SHUTDOWN: loading.LoadingScreen,
        }
        cls = mapping[state]
        return cls(self.ctx, self.app)

    # ---- 循环 ----

    def handle_event(self, event) -> None:
        if self.screen is None:
            return
        sc = self.screen.handle_event(event)
        if isinstance(sc, StateChange):
            self.request(sc.to_state, sc.payload)

    def update(self, now_ms: int) -> None:
        if self.screen is None:
            return
        sc = self.screen.update(now_ms)
        if isinstance(sc, StateChange):
            self.request(sc.to_state, sc.payload)

    def request(self, to_state: State, payload: Optional[dict] = None) -> None:
        """请求转移；钩子可以接管（延后到动画结束再真正转移）。"""
        payload = payload or {}
        if self.on_transition_request is not None and self.on_transition_request(to_state, payload):
            return
        self.transition(to_state, payload)

    def render(self, fb) -> None:
        if self.screen is not None:
            self.screen.render(fb)
