"""Runtime：编排 FPGA worker / Game / Render / Display，维护 App 服务。

屏幕切换统一走「滑动门」过场：
关门（旧画面冻结）→ 门后换状态 → 开门（开门瞬间新画面与新音乐一起出现）。
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable, List, Optional

from config import CONFIG, tick_to_ms
from content.models import GameResult, State
from content.song_catalog import RANDOM_ENTRY, SongCatalog
from audio.loop_music import LoopMusicPlayer
from audio.preview_music import PreviewMusicPlayer
from audio.song_stream import SongStreamPlayer
import game_log
from core.game_clock import GameClock
from core.loader import CatalogLoader
from core.state_machine import StateMachine
from gameplay.game_session import GameSession, replay_skip_ms
from hardware.fpga_link import FpgaLink
from render.framebuffer import Framebuffer
from render.screens.base import RenderContext
from render.sliding_door import SlidingDoor
from storage.grade_store import GradeStore
from storage.screenshot import save_screenshot


def _cubic_out(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 1.0 - (1.0 - u) ** 3


_EASERS = {"CUBIC_OUT": _cubic_out, "LINEAR": lambda u: max(0.0, min(1.0, u))}


class Runtime:
    # 需要滑动门过场的状态切换
    WIPE_PAIRS = frozenset({
        (State.LOADING, State.TITLE),
        (State.TITLE, State.SONG_SELECT),
        (State.SONG_SELECT, State.GAME_PREPARE),
        (State.SONG_SELECT, State.EXIT_CONFIRM),
        (State.GAME_PREPARE, State.RESULT),
        (State.PLAYING, State.RESULT),
        (State.RESULT, State.SONG_SELECT),
        (State.PAUSE, State.SONG_SELECT),
        (State.PAUSE, State.GAME_PREPARE),
        (State.EXIT_CONFIRM, State.SONG_SELECT),
    })

    def __init__(self, fpga: FpgaLink, display=None, grade_store: Optional[GradeStore] = None,
                 *, autoplay: bool = False, autoplay_jitter_ms: int = 0,
                 level_mute: bool = False, invincible: bool = False,
                 title_menu_mute: bool = False, sync_load: bool = True,
                 initial_song_id: Optional[str] = None) -> None:
        self.fpga = fpga
        self.display = display
        self.ctx = RenderContext()
        self.clock = GameClock()
        self.grade_store = grade_store if grade_store is not None else GradeStore()
        self.catalog: SongCatalog = SongCatalog()
        self.sm = StateMachine(self.ctx, self)
        self.sm.on_transition_request = self._on_transition_request

        # 关卡参数（测试工具注入）
        self.autoplay = autoplay
        self.autoplay_jitter_ms = autoplay_jitter_ms
        self.level_mute = level_mute
        self.invincible = invincible
        self.sync_load = sync_load

        # 音频
        self.title_music = LoopMusicPlayer(self.fpga, mute=title_menu_mute)
        self.result_music = LoopMusicPlayer(self.fpga)
        self.preview = PreviewMusicPlayer(self.fpga, mute=title_menu_mute)
        # 尾奏：关卡音乐流在会话结束后移交到这里继续播（跨关门/加载/开门）
        self._outro_music: Optional[SongStreamPlayer] = None
        self._result_bgm_started = False
        self._result_bgm_pending = False

        # 加载
        self.load_progress = 0.0        # 真实进度
        self.load_display = 0.0         # 显示进度（动画值）
        self.load_errors: List[str] = []
        self._loader: Optional[CatalogLoader] = None
        self._load_stage = "idle"
        self._load_hold_until_ms = 0
        self._bar_from = 0.0
        self._bar_to = 0.0
        self._bar_start_ms = 0

        # 会话 / 结果
        self.session: Optional[GameSession] = None
        self.current_result: Optional[GameResult] = None
        self._current_song_id: Optional[str] = None
        self._return_song_id: Optional[str] = initial_song_id or RANDOM_ENTRY
        self._result_shot_pending = False

        # 滑动门过场
        self.door = SlidingDoor(self.ctx)
        self._wipe: Optional[str] = None          # None | "closing" | "opening"
        self._wipe_to: Optional[State] = None
        self._wipe_payload: dict = {}
        self._wipe_on_closed: Optional[Callable[[int], None]] = None
        self._wipe_reopen = True
        self._skip_hook = False

        self._now_ms = 0
        self.shutdown = False
        self.fb = Framebuffer()

    # ---- 状态转移拦截 ----

    def _on_transition_request(self, to_state: State, payload: dict) -> bool:
        """拦截需要过场的转移；返回 True 表示已接管（延后执行）。"""
        if self._skip_hook or self._wipe is not None:
            return False
        if to_state is State.SHUTDOWN:
            # 退出：只关门，门关上后结束进程
            self._begin_wipe(State.SHUTDOWN, payload, reopen=False)
            return True
        if (self.sm.state, to_state) not in self.WIPE_PAIRS:
            return False
        self._begin_wipe(to_state, payload)
        return True

    def _begin_wipe(self, to_state: Optional[State], payload: dict,
                    on_closed: Optional[Callable[[int], None]] = None,
                    reopen: bool = True) -> None:
        if self.door.is_closed:
            # 门已关着（例如关卡刚结束）：直接换状态并开门，不重播关门动画
            if on_closed is not None:
                on_closed(self._now_ms)
            if to_state is not None:
                self._transition_now(to_state, payload)
            if reopen:
                self.door.start_open(self._now_ms)
                self._wipe = "opening"
            return
        self._wipe = "closing"
        self._wipe_to = to_state
        self._wipe_payload = payload
        self._wipe_on_closed = on_closed
        self._wipe_reopen = reopen
        if to_state is not None:
            game_log.log_wipe_close(to_state.value)
        self.door.start_close(self._now_ms)

    def _transition_now(self, to_state: State, payload: dict) -> None:
        self._skip_hook = True
        try:
            self.sm.transition(to_state, payload)
        finally:
            self._skip_hook = False

    def _advance_wipe(self, now_ms: int) -> None:
        if self._wipe == "closing":
            if not self.door.is_closed:
                return
            if self._wipe_on_closed is not None:
                self._wipe_on_closed(now_ms)
            if self._wipe_to is not None:
                self._transition_now(self._wipe_to, self._wipe_payload)
                self._wipe_to = None
            self._wipe_on_closed = None
            if self._wipe_reopen:
                self.door.start_open(now_ms)
                self._wipe = "opening"
            else:
                self._wipe = None
        elif self._wipe == "opening":
            if self.door.is_open:
                self._wipe = None
                game_log.log_wipe_open(self.sm.state.value)
                # 确认退出开门瞬间：武装按键（此后 1s 内 K1~K5 无效）
                if self.sm.state is State.EXIT_CONFIRM:
                    self.sm.screen.arm(self._now_ms)
                # 结束展示开门瞬间：若尾奏已播完（或没有尾奏），起结算 BGM；
                # 否则等尾奏播完再起（step 中检查）。
                if (self.sm.state is State.RESULT and not self._result_bgm_started
                        and self.current_result is not None):
                    if self._outro_music is None or not self._outro_music.active \
                            or self._outro_music.finished:
                        self._start_result_bgm()
                    else:
                        self._result_bgm_pending = True

    def _start_result_bgm(self) -> None:
        self._result_bgm_started = True
        self._result_bgm_pending = False
        if self.current_result is not None:
            self.result_music.start_for_status(self.current_result.status)

    def _feed_outro_music(self, status) -> None:
        """尾奏续播：RESULT/过场期间持续喂关卡音乐流；播完触发 pending 的结算 BGM。"""
        if self._outro_music is not None and self._outro_music.active:
            self._outro_music.update(status.game_tick, status)
            if self._outro_music.finished and self._result_bgm_pending \
                    and self.sm.state is State.RESULT:
                self._start_result_bgm()

    @property
    def wiping(self) -> bool:
        return self._wipe is not None

    # ---- App 服务（screens 使用） ----

    def on_transition(self, to_state: State, payload: dict) -> None:
        if to_state is State.GAME_PREPARE:
            self._return_song_id = payload.get("return_to", self._current_song_id or RANDOM_ENTRY)
            song_id = payload.get("song_id") or self._current_song_id
            self._stop_session()
            self.preview.stop()
            self.title_music.stop()
            # REPLAY：有前奏时跳到「前奏还剩 3s」的位置
            skip_ms = 0
            replay = bool(payload.get("replay"))
            if replay:
                game_log.log_pause_choice_replay()
                if song_id is not None:
                    pkg = self.catalog.get(song_id)
                    if pkg is not None:
                        skip_ms = replay_skip_ms(pkg, CONFIG.TIMING.START_DELAY_MS)
            self._start_game(song_id, skip_ms=skip_ms, replay=replay)
        elif to_state is State.PLAYING:
            if payload.get("command") == "continue" and self.session is not None:
                if self.session.state == GameSession.PAUSE:
                    game_log.log_pause_choice_continue()
                    self.session.resume()
        elif to_state is State.SONG_SELECT:
            # 标题音乐在门完全关上后停（on_transition 于关门瞬间调用）
            self.title_music.stop()
            if "return_to" not in payload:
                payload["return_to"] = self._return_song_id
            self.result_music.stop()
            entry = payload.get("return_to") or RANDOM_ENTRY
            stream: Optional[SongStreamPlayer] = None
            if self._outro_music is not None and self._outro_music.active:
                stream = self._outro_music        # 结算返回：尾奏未完 -> 接管
                self._outro_music = None
                game_log.log_result_return_menu()
            elif self.session is not None and self.session.state == GameSession.PAUSE:
                # 暂停返回菜单：音乐继续 = 视为尾奏 / 预览第一遍。
                # 重锚点续播：正在发声的音符截断续响，无断口。
                game_log.log_pause_choice_menu()
                stream = self.session.music
                self.session.stop(keep_audio=True)
                pause_tick = self.fpga.poll()[1].game_tick
                stream.reanchor(pause_tick)
                self.fpga.resume_game()            # 解冻计时器，让音乐续播
            self._stop_session(keep_audio=stream is not None)
            self.current_result = None
            if stream is not None and stream.active and not stream.finished:
                self.preview.takeover(stream, entry)
        elif to_state is State.RESULT:
            # 结算 BGM 不在开门前起：等 max(尾奏结束, 开门瞬间)（见 _advance_wipe/step）
            self._result_bgm_started = False
        elif to_state is State.TITLE:
            pass
        elif to_state is State.EXIT_CONFIRM:
            self.preview.stop()
            self.title_music.stop()
        elif to_state is State.SHUTDOWN:
            self.title_music.stop()
            self.result_music.stop()
            self.preview.stop()
            if self._outro_music is not None:
                self._outro_music.stop()
                self._outro_music = None
            self.shutdown = True

    def start_title_music(self) -> None:
        self.title_music.start_midi(CONFIG.PATHS.TITLE_MUSIC)

    def stop_title_music(self) -> None:
        self.title_music.stop()

    def stop_all_music(self) -> None:
        self.title_music.stop()
        self.result_music.stop()
        self.preview.stop()
        if self._outro_music is not None:
            self._outro_music.stop()
            self._outro_music = None
        self.fpga.stop_game()
        self.fpga.clear_audio()

    def start_preview(self, song_id: str) -> None:
        """菜单选中项变化：登记预览目标（200ms 防抖，期间继续播旧歌）。"""
        self.preview.select(song_id, self._now_ms)

    def stop_preview(self) -> None:
        self.preview.stop()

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

    # ---- 引导 / 加载 ----

    def boot(self) -> None:
        """开始加载。sync_load=True 时阻塞到加载完成（测试用）。"""
        self.sm.transition(State.LOADING)
        self._load_stage = "stage"
        self._set_load(0.05)
        if not self.sync_load:
            return
        while self._load_stage != "done":
            self._load_step(self._now_ms)
            self._now_ms += 1
        # 同步模式：显示进度直接对齐，并把门过场走完，保证返回时已进入 TITLE
        self.load_display = self.load_progress
        while self._wipe is not None:
            self._now_ms += 16
            self.door.update(self._now_ms)
            self._advance_wipe(self._now_ms)

    def _set_load(self, actual: float) -> None:
        actual = max(0.0, min(1.0, actual))
        if abs(actual - self.load_progress) > 1e-6:
            self._bar_from = self.load_display
            self._bar_to = actual
            self._bar_start_ms = self._now_ms
            self.load_progress = actual

    def _load_step(self, now_ms: int) -> None:
        """推进加载状态机（主线程）。"""
        stage = self._load_stage
        if stage == "stage":
            # 1) FPGA 自检 15%
            fpga_ok = self.fpga.ping()
            game_log.log_load_fpga(fpga_ok)
            if not fpga_ok:
                self.load_errors.append("FPGA PING Failed")
            self._set_load(0.15)
            game_log.log_load_stage("FPGA Self-Test", 15)
            # 2) 蜂鸣器自检 5%
            self._set_load(0.20)
            game_log.log_load_stage("Buzzer Self-Test", 20)
            # 3) grade.json 10%
            grade_err = ""
            try:
                self.grade_store.load()
            except OSError as exc:
                grade_err = str(exc)
                self.load_errors.append(f"grade.json load failed: {exc}")
            game_log.log_load_grade(not grade_err, grade_err)
            self._set_load(0.30)
            game_log.log_load_stage("Grade Load", 30)
            # 4) 歌曲目录 + 预览计划 70%（后台线程）
            game_log.log_load_stage("Song list and Preview Plans", 30)
            self._loader = CatalogLoader()
            self._loader.start()
            self._load_stage = "songs"
            return

        if stage == "songs":
            loader = self._loader
            assert loader is not None
            if self.sync_load:
                loader.join()          # 同步模式：直接等后台线程结束
            self._set_load(0.30 + 0.70 * loader.progress)
            if loader.done:
                if loader.error is not None:
                    self.load_errors.append(f"Song loading failed: {loader.error}")
                self.catalog = loader.catalog
                self.preview.plans = loader.plans  # type: ignore[assignment]
                self.load_errors.extend(str(e) for e in self.catalog.errors if e.fatal)
                if not self.catalog.packages:
                    self.load_errors.append("No valid songs available. Failed")
                game_log.log_load_done(len(self.catalog.packages))
                game_log.log_load_stage("All Loaded", 100)
                self._set_load(1.0)
                self._load_stage = "hold"
                self._load_hold_until_ms = now_ms + CONFIG.TIMING.LOADING_HOLD_MS
            return

        if stage == "hold":
            if now_ms >= self._load_hold_until_ms:
                self._load_stage = "done"
                # 关门 -> 开门；开门瞬间切到 TITLE 并播放标题音乐
                self._begin_wipe(State.TITLE, {})
            return

    def _update_bar(self, now_ms: int) -> None:
        easing = _EASERS.get(CONFIG.RENDER.LOADING_BAR_EASING, _cubic_out)
        dur = max(1, CONFIG.TIMING.LOADING_BAR_TWEEN_MS)
        u = (now_ms - self._bar_start_ms) / dur
        if u >= 1.0:
            self.load_display = self._bar_to
        else:
            self.load_display = self._bar_from + (self._bar_to - self._bar_from) * easing(u)

    # ---- 游戏 ----

    def _start_game(self, song_id: Optional[str], skip_ms: int = 0,
                    replay: bool = False) -> None:
        if song_id is None:
            return
        pkg = self.catalog.get(song_id)
        if pkg is None:
            self.load_errors.append(f"Song {song_id} is invalid")
            self._transition_now(State.SONG_SELECT, {"return_to": self._return_song_id or RANDOM_ENTRY})
            return
        self._current_song_id = song_id
        self.session = GameSession(
            pkg, self.fpga, self.clock,
            autoplay=self.autoplay,
            start_delay_ms=CONFIG.TIMING.START_DELAY_MS,
            autoplay_jitter_ms=self.autoplay_jitter_ms,
            mute=self.level_mute,
            invincible=self.invincible,
            skip_ms=skip_ms,
        )
        self.session.prepare()
        game_log.log_level_prepare(
            song_id, len(self.session.chart_notes), self.session.total_judgments,
            len(self.session.audio_events), len(pkg.breaks))
        game_log.log_level_start(
            song_id, replay=replay,
            has_intro=self.session.has_intro,
            intro_seconds=tick_to_ms(self.session.intro_tick) / 1000.0,
            skip_ms=skip_ms)

    def _stop_session(self, keep_audio: bool = False) -> None:
        if self.session is not None:
            self.session.stop(keep_audio=keep_audio)
        self.session = None

    def _prepare_result(self, now_ms: int) -> None:
        """门关好后：生成结算数据（切状态由 wipe 完成）。"""
        if self.session is None:
            return
        game_log.log_result_build()
        now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        result = self.session.finish(now)
        self.current_result = result
        try:
            self.grade_store.record(result)
            self.grade_store.save()
        except OSError as exc:
            self.load_errors.append(f"grade.json write failed: {exc}")
        self._result_shot_pending = True   # 截图延后到门全开后
        game_log.log_result(result)
        # 音乐移交：正常结束保留音乐流（尾奏继续），失败时流已停止
        stream = self.session.music
        if stream.active and not stream.finished:
            self._outro_music = stream
            now_tick = self.session.clock.current_game_tick
            game_log.log_outro_takeover(
                int(tick_to_ms(stream.remaining_tick(now_tick)) / 1000.0))
        self._stop_session(keep_audio=self._outro_music is not None)

    def _finish_game(self, now_ms: int) -> None:
        """关卡结束：关门 -> 生成结果 -> 开门（尾奏跨过场不断）。"""
        if self._wipe is not None:
            return
        self._begin_wipe(State.RESULT, {}, on_closed=self._prepare_result)

    # ---- 主循环 ----

    def step(self, now_ms: int) -> None:
        if self.shutdown:
            return
        self._now_ms = now_ms
        self.door.update(now_ms)

        if self._load_stage not in ("idle", "done"):
            self._load_step(now_ms)
            self._update_bar(now_ms)

        if self._wipe is not None:
            self._advance_wipe(now_ms)
            state = self.sm.state
            if state in (State.GAME_PREPARE, State.PLAYING, State.PAUSE):
                # 开门瞬间关卡就开始（3s 准备从开门那一刻计时）
                self._step_game(now_ms)
            else:
                self._update_non_game(now_ms, allow_input=False)
        else:
            state = self.sm.state
            if state in (State.GAME_PREPARE, State.PLAYING, State.PAUSE):
                self._step_game(now_ms)
            else:
                self._update_non_game(now_ms, allow_input=True)

        self.sm.render(self.fb)
        self.door.render(self.fb)
        if (self.sm.state is State.RESULT and self._result_shot_pending
                and self.door.is_open and self._wipe is None):
            self._result_shot_pending = False
            try:
                if self.current_result is not None:
                    path = save_screenshot(self.fb, self.current_result.song_id)
                    if path is not None:
                        game_log.log_result_shot(path)
            except OSError as exc:
                game_log.log_result_shot_fail(str(exc))
                self.load_errors.append(f"Screenshot save failed: {exc}")
        if self.display is not None:
            self.display.write(self.fb)

    def _update_non_game(self, now_ms: int, allow_input: bool) -> None:
        events, status = self.fpga.poll()
        if allow_input:
            for e in events:
                self.sm.handle_event(e)
        state = self.sm.state
        self.sm.update(now_ms)
        if state is State.RESULT:
            self.result_music.update(status)
            self._feed_outro_music(status)
        elif state is State.SONG_SELECT:
            self.preview.update(now_ms, status)
        elif state is State.TITLE:
            self.title_music.update(status)

    def _step_game(self, now_ms: int) -> None:
        state = self.sm.state
        if state is State.GAME_PREPARE:
            if self.session is not None and self.session.update_prepare(now_ms):
                self.session.start_playing()
                self._transition_now(State.PLAYING, {})
        elif state is State.PLAYING:
            if self._wipe is not None:
                # 关门/开门过场中：冻结关卡判定，但继续喂音乐（尾奏不断）
                if self.session is not None and self.session.state == GameSession.ENDED:
                    _, st = self.fpga.poll()
                    self.session.music.update(st.game_tick, st)
                return
            if self.session is not None:
                self.session.tick()
                if self.session.state == GameSession.ENDED:
                    self._finish_game(now_ms)
                elif self.session.pause_requested:
                    # K5 长按：进入暂停（长键 Tail 按暂停时刻判定）
                    self.session.pause(self.session.pause_request_tick)
                    self._transition_now(State.PAUSE, {})
        elif state is State.PAUSE:
            events, _ = self.fpga.poll()
            for e in events:
                if self.session is not None and not self.session.track_pause_input(e):
                    continue
                self.sm.handle_event(e)
            self.sm.update(now_ms)

    def close(self) -> None:
        self._stop_session()
        self.title_music.stop()
        self.result_music.stop()
        self.preview.stop()
        if self._outro_music is not None:
            self._outro_music.stop()
            self._outro_music = None
        self.fpga.close()
