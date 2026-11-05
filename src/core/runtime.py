"""Runtime：编排 FPGA worker / Game / Render / Display，维护 App 服务。

注意：本版本为单线程可测试实现，线程化（display worker / fpga worker）在硬件整合
阶段（M17）按 docs/ARCHITECTURE.md 的线程模型补齐。
"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from config import CONFIG
from content.models import GameResult, State
from audio.preview_music import PreviewMusicPlayer
from audio.result_music import ResultMusicPlayer
from content.song_catalog import RANDOM_ENTRY, SongCatalog, build_catalog
from core.game_clock import GameClock
from core.state_machine import StateMachine
from gameplay.game_session import GameSession
from hardware.fpga_link import FpgaLink
from render.framebuffer import Framebuffer
from render.screens.base import RenderContext
from render.sliding_door import SlidingDoor
from storage.grade_store import GradeStore
from storage.screenshot import save_screenshot


class Runtime:
    def __init__(self, fpga: FpgaLink, display=None, grade_store: Optional[GradeStore] = None) -> None:
        self.fpga = fpga
        self.display = display
        self.ctx = RenderContext()
        self.clock = GameClock()
        self.grade_store = grade_store if grade_store is not None else GradeStore()
        self.catalog: SongCatalog = SongCatalog()
        self.preview = PreviewMusicPlayer(self.fpga)
        self.sm = StateMachine(self.ctx, self)

        self.load_progress = 0.0
        self.load_errors: List[str] = []
        self.session: Optional[GameSession] = None
        self.current_result: Optional[GameResult] = None
        self.result_music = ResultMusicPlayer(self.fpga)
        self.door = SlidingDoor(self.ctx)
        self._now_ms = 0                  # 最近一次 step 的单调时间（预览延迟用）
        self._door_armed = False          # 关卡加载完成，待开门
        self._finish_pending = False      # 关卡已结束，等待门关上后进入结算
        self._result_shot_pending = False  # 等门全开后再保存截图
        self._replay_pending = False      # REPLAY：等待关门动画完成再重建 Session
        self._replay_close_started = False
        self._replay_song_id: Optional[str] = None
        self._current_song_id: Optional[str] = None
        self._return_song_id: Optional[str] = RANDOM_ENTRY
        self.shutdown = False
        self.fb = Framebuffer()

    # ---- 状态机钩子 ----

    def on_transition(self, to_state: State, payload: dict) -> None:
        if to_state is State.GAME_PREPARE:
            self._return_song_id = payload.get("return_to", self._current_song_id or RANDOM_ENTRY)
            song_id = payload.get("song_id") or self._current_song_id
            if payload.get("replay"):
                # REPLAY：先关门动画（盖住暂停画面），门关好后在 step 中重建 Session 并开门
                self._replay_pending = True
                self._replay_close_started = False
                self._replay_song_id = song_id
                return
            self._stop_session()
            self._start_game(song_id)
            # 进入关卡即盖上滑动门；加载完成后在首个 step 开门
            self.door.close_now()
            self._door_armed = True
        elif to_state is State.PLAYING:
            if payload.get("command") == "continue" and self.session is not None:
                if self.session.state == GameSession.PAUSE:
                    self.session.resume()
        elif to_state is State.SONG_SELECT:
            if "return_to" not in payload:
                payload["return_to"] = self._return_song_id
            self.result_music.stop()
            self._stop_session()
            self.current_result = None
        elif to_state is State.TITLE:
            self.result_music.stop()
        elif to_state is State.SHUTDOWN:
            self.result_music.stop()
            self.shutdown = True

    # ---- App 服务（screens 使用） ----

    def start_title_music(self) -> None:
        self.fpga.stop_game()
        self.fpga.clear_audio()

    def stop_title_music(self) -> None:
        self.fpga.clear_audio()

    def stop_all_music(self) -> None:
        self.fpga.stop_game()
        self.fpga.clear_audio()

    def start_preview(self, song_id: str) -> None:
        """切歌预览：停旧音乐 -> 等 PREVIEW_DELAY_MS -> 播新预览（由 step 驱动启动）。"""
        now_ms = self._now_ms
        if song_id == RANDOM_ENTRY:
            self.preview.request_random(now_ms)
            return
        pkg = self.catalog.get(song_id)
        if pkg is None:
            self.preview.stop()
            return
        self.preview.request_song(pkg, now_ms)

    def stop_preview(self) -> None:
        self.preview.stop()

    def set_preview_mute(self, mute: bool) -> None:
        self.preview.mute = mute

    def pause_game_music(self) -> None:
        if self.session is not None:
            self.session.fpga.pause_game()

    def current_snapshot(self):
        if self.session is not None:
            return self.session.snapshot()
        return None

    def current_song_id(self) -> Optional[str]:
        return self._current_song_id

    def return_song_id(self) -> str:
        return self._return_song_id or RANDOM_ENTRY

    # ---- 引导 ----

    def boot(self) -> None:
        self.sm.transition(State.LOADING)
        # 1) 屏幕硬件 5%
        self.load_progress = 0.05
        # 2) FPGA 自检 10%
        if self.fpga.ping():
            self.load_progress += 0.10
        else:
            self.load_errors.append("FPGA PING 失败")
        # 3) 蜂鸣器自检 5%
        self.load_progress += 0.05
        # 4) grade.json 10%
        self.grade_store.load()
        self.load_progress += 0.10
        # 5) 歌曲资源 70%
        def on_song(frac: float) -> None:
            self.load_progress = 0.30 + 0.70 * frac
        self.catalog = build_catalog(progress_callback=on_song)
        self.load_errors.extend(str(e) for e in self.catalog.errors if e.fatal)
        self.load_progress = 1.0

        if not self.catalog.packages:
            self.load_errors.append("无有效歌曲，启动失败")
        self.sm.transition(State.TITLE)

    # ---- 游戏 ----

    def _start_game(self, song_id: Optional[str]) -> None:
        if song_id is None:
            return
        pkg = self.catalog.get(song_id)
        if pkg is None:
            self.load_errors.append(f"歌曲 {song_id} 无效")
            self.sm.transition(State.SONG_SELECT)
            return
        self._current_song_id = song_id
        self.session = GameSession(pkg, self.fpga, self.clock)
        self.session.prepare()

    def _stop_session(self) -> None:
        if self.session is not None:
            self.session.stop()
        self.session = None

    def _finish_game(self, now_ms: int = 0) -> None:
        if self.session is None:
            return
        self._finish_pending = False
        now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        result = self.session.finish(now)
        self.current_result = result
        try:
            self.grade_store.record(result)
            self.grade_store.save()
        except OSError as exc:
            self.load_errors.append(f"grade.json 写入失败: {exc}")
        self.sm.transition(State.RESULT)
        # 开门动画开始的瞬间播放结算 BGM；截图延后到门全开
        self.door.start_open(now_ms)
        self.result_music.start_for_status(result.status)
        self._result_shot_pending = True

    # ---- 主循环 ----

    def step(self, now_ms: int) -> None:
        if self.shutdown:
            return
        self._now_ms = now_ms
        self.door.update(now_ms)
        state = self.sm.state
        if state in (State.GAME_PREPARE, State.PLAYING, State.PAUSE):
            self._step_game(now_ms)
        else:
            events, status = self.fpga.poll()
            for e in events:
                self.sm.handle_event(e)
            self.sm.update(now_ms)
            if state is State.RESULT:
                self.result_music.update(status.game_tick, status)
            elif state is State.SONG_SELECT:
                self.preview.update(now_ms, status)
        self.sm.render(self.fb)
        self.door.render(self.fb)
        # 结算截图等门全开后再保存（避免拍到门）
        if state is State.RESULT and self._result_shot_pending and self.door.is_open:
            self._result_shot_pending = False
            try:
                if self.current_result is not None:
                    save_screenshot(self.fb, self.current_result.song_id)
            except OSError as exc:
                self.load_errors.append(f"截图保存失败: {exc}")
        if self.display is not None:
            self.display.write(self.fb)

    def _step_game(self, now_ms: int) -> None:
        state = self.sm.state
        if state is State.GAME_PREPARE:
            if self._replay_pending:
                # REPLAY：先关门（动画），门关好后停止旧 Session、重建新 Session 再开门
                if not self._replay_close_started:
                    self._replay_close_started = True
                    self.door.start_close(now_ms)
                elif self.door.is_closed:
                    self._replay_pending = False
                    self._replay_close_started = False
                    self._stop_session()
                    self._start_game(self._replay_song_id or self._current_song_id)
                    self._replay_song_id = None
                    self.door.start_open(now_ms)
                return
            if self._door_armed and self.door.is_closed:
                # 加载完成：开门动画开始的瞬间开始关卡（进入准备阶段）
                self._door_armed = False
                self.door.start_open(now_ms)
            if self.session is not None and self.session.update_prepare(now_ms):
                self.session.start_playing()
                self.sm.transition(State.PLAYING)
        elif state is State.PLAYING:
            if self._finish_pending:
                if self.door.is_closed:
                    # 门已关上：加载结算界面并开门
                    self._finish_game(now_ms)
                return
            if self.session is not None:
                self.session.tick()
                if self.session.state == GameSession.ENDED:
                    # 关卡结束：先关门，门关好后再进入结算
                    self._finish_pending = True
                    self.door.start_close(now_ms)
                elif self.session.pause_requested:
                    # K5 长按 500ms：进入暂停（长键 Tail 按暂停时刻判定）
                    self.session.pause(self.session.pause_request_tick)
                    self.sm.transition(State.PAUSE)
        elif state is State.PAUSE:
            events, _ = self.fpga.poll()
            for e in events:
                # 暂停前按住的键不路由给暂停菜单（输入重新武装）
                if self.session is not None and not self.session.track_pause_input(e):
                    continue
                self.sm.handle_event(e)
            self.sm.update(now_ms)

    def close(self) -> None:
        if self.session is not None:
            self.session.stop()
        self.result_music.stop()
        self.fpga.close()
