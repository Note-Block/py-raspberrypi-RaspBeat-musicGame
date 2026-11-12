"""GameSession：PLAYING 的中心对象，组合判定/血量/得分/连击/音频。

不把所有算法写在一个文件里；判定细节在 judge/input_matcher，数值在 health/score/combo。
"""
from __future__ import annotations

import random
from dataclasses import replace
from typing import Dict, List, Optional, Set, Tuple

from config import CONFIG, ms_to_tick, tick_to_ms
from content.models import (
    ChartNote, GameResult, Grade, InputEvent, InputType, JudgmentDisplay, JudgmentType,
    Key, LifeState, NoteType, SongPackage, Status, VisualState,
)
from audio.song_stream import SongStreamPlayer
from audio.voice_allocator import allocate_voices
import game_log
from core.game_clock import GameClock
from hardware.fpga_link import FpgaLink
from render.render_snapshot import BreakOverlayState
from . import judge as judge_mod
from .combo import Combo
from .grade import grade_for_accuracy
from .health import Health
from .input_matcher import InputMatcher, build_units
from .result import build_result, compute_accuracy
from .score import final_score, weight_of
from .status import status_for

# 音符渲染快照的时间窗口：音符越过判定线后仍会继续下落一段，留 400ms 余量
_NOTE_RENDER_TAIL_TICK = ms_to_tick(400)
_NOTE_ADVANCE_TICK = ms_to_tick(CONFIG.TIMING.NOTE_ADVANCE_MS)


def replay_skip_ms(package: SongPackage, start_delay_ms: int = 0) -> int:
    """REPLAY 跳前奏：返回应跳过的毫秒数（无前奏返回 0）。

    有前奏（第一个 key 到达判定线 > 4s）时，跳到「前奏还剩 3s」的位置。
    """
    first_head = min((n.head_time for n in package.chart_notes), default=0)
    arrival = first_head + ms_to_tick(start_delay_ms)
    threshold = ms_to_tick(CONFIG.TIMING.INTRO_KEY_THRESHOLD_MS)
    if arrival <= threshold:
        return 0
    return max(0, int(tick_to_ms(arrival - ms_to_tick(CONFIG.TIMING.REPLAY_INTRO_REMAIN_MS))))


class GameSession:
    PREPARE = "PREPARE"
    PLAYING = "PLAYING"
    PAUSE = "PAUSE"
    ENDED = "ENDED"

    def __init__(self, package: SongPackage, fpga: FpgaLink, clock: GameClock,
                 autoplay: bool = False, start_delay_ms: int = 0,
                 autoplay_jitter_ms: int = 0, mute: bool = False,
                 invincible: bool = False, skip_ms: int = 0) -> None:
        self.package = package
        self.fpga = fpga
        self.clock = clock
        self.autoplay = autoplay
        self.autoplay_jitter_ms = autoplay_jitter_ms
        self.invincible = invincible
        delay_tick = ms_to_tick(start_delay_ms)
        skip_tick = ms_to_tick(skip_ms)

        # 开始前静默 delay_tick：音乐与谱面整体后移，玩家先看到空轨道准备。
        if delay_tick:
            self.chart_notes = [
                replace(n, head_time=n.head_time + delay_tick,
                        tail_time=(n.tail_time + delay_tick) if n.tail_time is not None else None)
                for n in package.chart_notes
            ]
            music_notes = [
                replace(n, start_time=n.start_time + delay_tick,
                        end_time=n.end_time + delay_tick)
                for n in package.music_notes
            ]
        else:
            self.chart_notes = list(package.chart_notes)
            music_notes = list(package.music_notes)
        if skip_tick:
            # 跳过部分谱面。音乐不在 Session 侧左移：由 SongStreamPlayer 按
            # skip 锚定（跨界音符截断续响），避免音乐被双重位移导致与谱面不同步
            self.chart_notes = [
                replace(n, head_time=n.head_time - skip_tick,
                        tail_time=(n.tail_time - skip_tick) if n.tail_time is not None else None)
                for n in self.chart_notes
                if n.head_time >= skip_tick
            ]

        units = build_units(self.chart_notes)
        self.matcher = InputMatcher(units)
        self.health = Health()
        self.combo = Combo()
        self.total_judgments = len(units)
        self.pure = 0
        self.far = 0
        self.lost = 0
        self.score_weight = 0
        self.audio_events = allocate_voices(music_notes)
        self.music = SongStreamPlayer(fpga, mute=mute)
        self.state = self.PREPARE
        self.health_history: List[Tuple[int, int]] = [(0, CONFIG.JUDGE.START_HEALTH)]
        self.accuracy_history: List[Tuple[int, int]] = [(0, 100)]  # 每秒采样（秒, 准确率%）
        self._last_health_second = 0
        self.judgments: Dict[int, JudgmentDisplay] = {}
        self.note_by_id: Dict[int, ChartNote] = {n.note_id: n for n in self.chart_notes}
        self.song_total_tick = ms_to_tick(package.total_ms) + delay_tick
        # 前奏：第一个 key（含 START_DELAY 位移）到达判定线的游戏时刻。
        # 前 4s 内就有 key -> 无前奏；REPLAY 固定剩 3s。
        self.intro_tick = min((n.head_time for n in self.chart_notes), default=0)
        self.has_intro = (self.intro_tick > ms_to_tick(CONFIG.TIMING.INTRO_KEY_THRESHOLD_MS)
                          or skip_tick > 0)
        self.intro_fade_in = skip_tick == 0      # REPLAY 遮盖直接显示（无淡入）
        # 中场休息（游戏 tick 区间，已含 delay/skip 位移）
        self._breaks: List[Tuple[int, int]] = sorted(
            (b.start_time + delay_tick - skip_tick, b.end_time + delay_tick - skip_tick)
            for b in package.breaks
        )
        self._end_delay_start_tick: Optional[int] = None
        self._skip_tick = skip_tick
        self.result: Optional[GameResult] = None
        self._prepare_start_ms: Optional[int] = None
        self._auto_jitter: Dict[int, int] = {}  # 模拟人：unit_id -> 固定抖动（每单元只采样一次）
        # 暂停相关：K5 长按检测（FPGA 时间戳计算按住时长）与按键重新武装
        self._k5_down_tick: Optional[int] = None
        self._keys_down: Set[int] = set()        # K1~K4 当前物理按下
        self._waiting_release: Set[int] = set()  # 暂停前按住的键，恢复后必须先释放
        self.pause_requested = False
        self.pause_request_tick = 0
        # 日志一次性标记（前奏 / 中场休息的进入与离开只报一次）
        self._logged_intro = False
        self._logged_intro_done = False
        self._logged_break_idx = -1

    # ---- 生命周期 ----

    def prepare(self) -> None:
        self.fpga.prepare_game()
        self.clock.reset()  # 新 Session：游戏时钟归零（避免残留上一局的 game_tick）
        # 音乐流：事件表以关卡开始为基准；REPLAY 跳过前奏时整体左移 skip_tick
        self.music.start(self.audio_events, self.song_total_tick,
                         skip_tick=self._skip_tick, source=self.package.song_id)
        # 预装首批音频事件（3s lookahead）。开局即响（tick=0）的事件留到
        # start_playing 补发：避免 PREPARE 倒计时期间（谱面未动）蜂鸣器先响
        self.music.preload(self._status())

    def begin_prepare(self, now_ms: int) -> None:
        self.state = self.PREPARE
        self._prepare_start_ms = now_ms

    def update_prepare(self, now_ms: int) -> bool:
        """返回 True 表示 3s 准备结束，应转入 PLAYING。"""
        if self._prepare_start_ms is None:
            self.begin_prepare(now_ms)
        return now_ms - self._prepare_start_ms >= CONFIG.TIMING.PREPARE_MS

    def start_playing(self) -> None:
        self.fpga.start_game()
        self.clock.start()
        self.state = self.PLAYING
        # 开局即响的事件（REPLAY 跨界截断续响）此刻补发，与谱面同时开始
        self.music.flush_start(self._status())

    def pause(self, pause_tick: int) -> None:
        """进入暂停：停声（清队列+停 Voice），HOLDING 长键按暂停时刻判定 Tail。"""
        game_log.log_pause_enter()
        self.fpga.pause_game()
        self.clock.pause()
        self.state = self.PAUSE
        # 暂停期间蜂鸣器不得长鸣：清空未执行音频事件并停全部 Voice；
        # 恢复后由音乐流从暂停时刻之后的事件继续发送（下一个音符恢复发声）。
        self.music.interrupt(pause_tick)
        # 记录暂停瞬间仍按住的键：恢复后该键必须先释放，再产生新的 DOWN
        self._waiting_release = set(self._keys_down)
        self._k5_down_tick = None   # 触发暂停的长按重新武装
        self.pause_requested = False
        for lane in range(1, 5):
            tail = self.matcher.active_tail(lane)
            if tail is not None and tail.judgment_state is None:
                self._apply_tail_result(tail, judge_mod.judge_tail(pause_tick, tail.target_time),
                                        pause_tick)

    def resume(self) -> None:
        self.fpga.resume_game()
        self.clock.resume()
        self.state = self.PLAYING

    def track_pause_input(self, event: InputEvent) -> bool:
        """PAUSE 期间的按键簿记。返回 True 表示事件可路由给暂停菜单。"""
        lane = event.key.value
        if lane in (1, 2, 3, 4):
            if event.type is InputType.UP:
                self._keys_down.discard(lane)
                self._waiting_release.discard(lane)
                return False  # UP 不路由给暂停菜单
            if lane in self._waiting_release:
                return False  # 暂停前按住的键：此 DOWN 视为遗留
            self._keys_down.add(lane)
        return True

    def stop(self, keep_audio: bool = False) -> None:
        """结束会话。keep_audio=True 时保留音乐流（尾奏继续），不停止 FPGA 计时。

        - 正常结束/返回菜单：keep_audio=True（音乐由 Runtime/预览接管）。
        - 失败/放弃：keep_audio=False（立即停声）。
        """
        self.state = self.ENDED
        if not keep_audio:
            self.music.stop()

    # ---- 主更新 ----

    def tick(self) -> None:
        """游戏主循环一步：读 FPGA 输入 + 状态，推进判定与音频。"""
        events, status = self.fpga.poll()
        self.clock.update_system_tick(status.system_tick)
        self.clock.set_game_tick(status.game_tick)
        now = status.game_tick

        # K5 长按暂停检测：按住时长用 FPGA 时间戳计算（非 wall clock）
        for event in events:
            if event.key is Key.K5:
                if event.type is InputType.DOWN:
                    self._k5_down_tick = event.game_tick
                elif self._k5_down_tick is not None:
                    self._k5_down_tick = None
        if (self._k5_down_tick is not None
                and now - self._k5_down_tick >= ms_to_tick(CONFIG.TIMING.PAUSE_HOLD_MS)):
            self.pause_request_tick = now
            self.pause_requested = True
            self._k5_down_tick = None  # 触发后重新武装

        if self.autoplay:
            # 自动演奏：所有 Key 在到达 target 时自动 PURE（不读按键、不做判定/扣血）
            self._auto_play(now)
        else:
            for event in sorted(events, key=lambda e: (e.game_tick, e.sequence)):
                self.process_input(event)
            self._auto_lost(now)

        self._sample_health(now)
        self.music.update(now, status)
        self._log_timeline(now)

        if self.health.value <= 0 and not self.invincible:
            # 失败：立即结束音乐（尾奏不播），由 Runtime 进入失败结算
            self.state = self.ENDED
            self.music.stop()
            game_log.log_level_end_fail()
        elif self._all_resolved():
            # 最后一个 key 判定完成：等待 OUTRO_WAIT_MS 后结束。
            # 音乐不停：剩余音乐 = 尾奏，由 Runtime 跨过场继续播放。
            if self._end_delay_start_tick is None:
                self._end_delay_start_tick = now
            elif now - self._end_delay_start_tick >= ms_to_tick(CONFIG.TIMING.OUTRO_WAIT_MS):
                self.state = self.ENDED
                outro_s = int(tick_to_ms(self.music.remaining_tick(now)) / 1000.0)
                game_log.log_level_end_chart(outro_s)

    def _log_timeline(self, now: int) -> None:
        """前奏 / 中场休息的进入与离开日志（各只报一次）。"""
        if self.has_intro and now < self.intro_tick:
            if not self._logged_intro:
                seconds = int((tick_to_ms(self.intro_tick) - 1) / 1000.0) + 1  # 向上取整
                game_log.log_intro_start(seconds)
                self._logged_intro = True
        elif self.has_intro and not self._logged_intro_done:
            game_log.log_intro_end()
            self._logged_intro_done = True
        idx = next((i for i, (s, e) in enumerate(self._breaks) if s <= now < e), -1)
        if idx != self._logged_break_idx:
            if idx >= 0:
                s, e = self._breaks[idx]
                seconds = int((tick_to_ms(e - s) - 1) / 1000.0) + 1
                game_log.log_break_start(seconds)
            elif self._logged_break_idx >= 0:
                game_log.log_break_end()
            self._logged_break_idx = idx

    def _jitter_tick(self, unit_id: int) -> int:
        """模拟人手抖：±autoplay_jitter_ms 随机偏移，每个判定单元固定采样一次。"""
        if self.autoplay_jitter_ms <= 0:
            return 0
        if unit_id not in self._auto_jitter:
            self._auto_jitter[unit_id] = ms_to_tick(
                random.randint(-self.autoplay_jitter_ms, self.autoplay_jitter_ms))
        return self._auto_jitter[unit_id]

    def _auto_play(self, now: int) -> None:
        """自动演奏：按 target(+jitter) 模拟按键，走真实判定窗口。"""
        for lane in range(1, 5):
            # 长键 Tail：到 tail 时间(+jitter) 自动抬起
            tail = self.matcher.active_tail(lane)
            if tail is not None and tail.judgment_state is None:
                t = tail.target_time + self._jitter_tick(tail.unit_id)
                if t <= now:
                    self._apply_tail_result(tail, judge_mod.judge_tail(t, tail.target_time), t)
            # Head / 单键：到 target 时间(+jitter) 自动按下（长键按住中不按新键）
            while True:
                if self.matcher.active_tail(lane) is not None:
                    break
                heads = self.matcher.pending_heads(lane)
                if not heads or heads[0].judgment_state is not None:
                    break
                head = heads[0]
                t = head.target_time + self._jitter_tick(head.unit_id)
                if t > now:
                    break
                result = judge_mod.judge_down(t, head.target_time)
                if result is None:
                    result = JudgmentType.LOST  # 按下过晚（>+100ms）→ 等效未按
                self._apply_head_result(head, result, t)

    # ---- 输入判定 ----

    def process_input(self, event: InputEvent) -> None:
        lane = event.key.value
        if lane in (1, 2, 3, 4):
            if event.type is InputType.DOWN:
                if lane in self._waiting_release:
                    return  # 暂停前按住未释放：忽略此 DOWN
                self._keys_down.add(lane)
            else:  # UP
                self._keys_down.discard(lane)
                self._waiting_release.discard(lane)
        if event.type is InputType.DOWN:
            head = self.matcher.match_down(lane, event.game_tick)
            if head is not None:
                result = judge_mod.judge_down(event.game_tick, head.target_time)
                if result is not None:
                    self._apply_head_result(head, result, event.game_tick)
        else:  # UP
            tail = self.matcher.match_up(lane, event.game_tick)
            if tail is not None and tail.judgment_state is None:
                result = judge_mod.judge_tail(event.game_tick, tail.target_time)
                self._apply_tail_result(tail, result, event.game_tick)

    def _auto_lost(self, now: int) -> None:
        for lane in range(1, 5):
            for head in list(self.matcher.pending_heads(lane)):
                if head.judgment_state is None and judge_mod.is_overdue(head, now):
                    self._apply_head_result(head, JudgmentType.LOST, head.target_time + judge_mod.FAR_WINDOW_TICK)
                else:
                    break  # 队列按 target 排序，后续更晚
            tail = self.matcher.active_tail(lane)
            if tail is not None and tail.judgment_state is None and judge_mod.is_overdue(tail, now):
                self._apply_tail_result(tail, JudgmentType.LOST)
    def _apply_head_result(self, head, result: JudgmentType, event_tick: int) -> None:
        head.judgment_state = result
        head.matched_input_timestamp = event_tick
        tail = self.matcher.resolve_head(head, result)
        self._record(result)
        note = self.note_by_id.get(head.note_id)
        if note is not None:
            if result is JudgmentType.LOST:
                note.visual_state = VisualState.LOST
                if note.type is NoteType.LONG:
                    tail_unit = self.matcher.get_tail(head.note_id)
                    if tail_unit is not None and tail_unit.judgment_state is None:
                        self.matcher.force_lost_tail(head.note_id)
                        self._record(JudgmentType.LOST)  # Tail 也是一个判定单元
            else:
                if note.type is NoteType.SINGLE:
                    note.visual_state = VisualState.HIT_REMOVE
                else:
                    note.life_state = LifeState.HOLDING  # 等待 Tail
        self._push_judgment(head.lane, result, event_tick)
        self._log_judgment(note, head.lane, result, event_tick - head.target_time)

    def _apply_tail_result(self, tail, result: JudgmentType,
                           event_tick: Optional[int] = None) -> None:
        tail.judgment_state = result
        self.matcher.resolve_tail(tail, result)
        self._record(result)
        note = self.note_by_id.get(tail.note_id)
        if note is not None:
            note.visual_state = VisualState.HIT_REMOVE if result is not JudgmentType.LOST else VisualState.LOST
        # Tail 判定显示用 lane 不变
        self._push_judgment(tail.lane, result, tail.target_time)
        dt = (event_tick - tail.target_time) if event_tick is not None else None
        self._log_judgment(None, tail.lane, result, dt, is_tail=True)

    def _log_judgment(self, note, lane: int, result: JudgmentType,
                      dt: Optional[int], is_tail: bool = False) -> None:
        """逐 key 判定日志：类型 / 判定结果 / 延迟(ms) / 原因。"""
        if is_tail or (note is not None and note.type is NoteType.LONG):
            kind = "tail" if is_tail else "head_long"
        else:
            kind = "head"
        if dt is None:
            delta_ms = None
            cause = "miss"
        elif result is JudgmentType.LOST and not is_tail and dt >= 0:
            # Head 自动 LOST（无输入，超过判定窗）
            delta_ms = None
            cause = "miss"
        else:
            delta_ms = int(round(tick_to_ms(dt)))
            if result is JudgmentType.PURE:
                cause = "ok"      # PURE 即命中合格（OK），不再细分早/晚
            else:
                cause = "ok" if dt == 0 else ("early" if dt < 0 else "late")
        game_log.log_judgment(kind, lane, result.value, delta_ms, cause)

    def _record(self, result: JudgmentType) -> None:
        self.health.apply(result)
        self.combo.on_result(result)
        self.score_weight += weight_of(result)
        if result is JudgmentType.PURE:
            self.pure += 1
        elif result is JudgmentType.FAR:
            self.far += 1
        else:
            self.lost += 1

    def _push_judgment(self, lane: int, result: JudgmentType, event_tick: int) -> None:
        self.judgments[lane] = JudgmentDisplay(
            lane=lane, result=result,
            expire_time=event_tick + ms_to_tick(CONFIG.TIMING.JUDGMENT_DISPLAY_MS),
        )

    def _sample_health(self, now: int) -> None:
        second = now // CONFIG.TIMING.TICKS_PER_SEC
        if second > self._last_health_second:
            self._last_health_second = second
            self.health_history.append((second, self.health.value))
            judged = self.judged_count
            acc = 100 if judged == 0 else int(compute_accuracy(self.pure, judged))
            self.accuracy_history.append((second, acc))

    def _all_resolved(self) -> bool:
        for lane in range(1, 5):
            if self.matcher.pending_heads(lane):
                return False
            if self.matcher.active_tail(lane) is not None:
                return False
        return True

    @property
    def judged_count(self) -> int:
        """目前已判定的 key 数（短键 + 长键头/尾 + LOST 也算）。"""
        return self.pure + self.far + self.lost

    def overlay_state(self) -> Optional[BreakOverlayState]:
        """休息倒计时遮盖状态（前奏 / 中场休息），渲染层只读。

        前奏：游戏开始淡入 1s；剩 1s 淡出（与第一个 key 到达同时完全移出）。
        REPLAY：遮盖直接显示（无淡入），倒计时从 03 开始。
        中场休息：休息开始淡入、剩 1s 淡出。
        """
        now = self.clock.current_game_tick
        fade_tick = ms_to_tick(CONFIG.TIMING.BREAK_FADE_MS)

        if self.has_intro and now < self.intro_tick:
            remaining = self.intro_tick - now
            if remaining <= fade_tick:
                # 剩余 1s：淡出，与 key 到达同时完全移出
                return BreakOverlayState(
                    remaining_tick=remaining, total_tick=self.intro_tick, fade="out",
                    fade_elapsed_ms=max(0, int(tick_to_ms(now - (self.intro_tick - fade_tick)))))
            if self.intro_fade_in and now < fade_tick:
                # 关卡开始淡入（0~1s）
                return BreakOverlayState(
                    remaining_tick=remaining, total_tick=self.intro_tick, fade="in",
                    fade_elapsed_ms=max(0, int(tick_to_ms(now))))
            return BreakOverlayState(remaining_tick=remaining, total_tick=self.intro_tick)

        for start, end in self._breaks:
            if start <= now < end:
                remaining = end - now
                if remaining <= fade_tick:
                    return BreakOverlayState(
                        remaining_tick=remaining, total_tick=end - start, fade="out",
                        fade_elapsed_ms=max(0, int(tick_to_ms(now - (end - fade_tick)))))
                if now - start < fade_tick:
                    return BreakOverlayState(
                        remaining_tick=remaining, total_tick=end - start, fade="in",
                        fade_elapsed_ms=max(0, int(tick_to_ms(now - start))))
                return BreakOverlayState(remaining_tick=remaining, total_tick=end - start)
        return None

    def _status(self):
        return self.fpga.poll()[1]

    # ---- 结果 ----

    def finish(self, completed_at: str) -> GameResult:
        score = final_score(self.score_weight, self.total_judgments, self.far > 0 or self.lost > 0)
        status = status_for(
            self.health.value, score, self.pure, self.far, self.lost,
            self.combo.max, self.total_judgments,
        )
        # 等级按准确率；血条归零失败强制 D
        if status is Status.L:
            grade = Grade.D
        else:
            grade = grade_for_accuracy(compute_accuracy(self.pure, self.judged_count))
        history = list(self.health_history)
        acc_history = list(self.accuracy_history)
        # 失败(L)结算：生命值/准确率都按 0 记录（曲线落底，准确率在失败时刻瞬间归 0）
        if status.value == "L":
            if history and history[-1][1] != 0:
                history.append((history[-1][0], 0))
            if acc_history and acc_history[-1][1] != 0:
                acc_history.append((acc_history[-1][0], 0))
        result = build_result(
            song_id=self.package.song_id, score=score, grade=grade, status=status,
            pure=self.pure, far=self.far, lost=self.lost,
            max_combo=self.combo.max, health_history=tuple(history),
            accuracy_history=tuple(acc_history),
            completed_at=completed_at,
        )
        self.result = result
        return result

    # ---- 渲染快照 ----

    def snapshot(self) -> "GameplaySnapshot":
        from render.render_snapshot import GameplaySnapshot, NoteRenderInfo
        now = self.clock.current_game_tick
        score = final_score(self.score_weight, self.total_judgments, self.far > 0 or self.lost > 0)
        judged = self.judged_count
        # 等级按准确率实时判定；HUD 显示向下取整（59.9 -> 59）。
        # 开局默认准确率 100%：等级 S、显示 100%。
        if judged == 0:
            grade = Grade.S
            accuracy_display = 100
        else:
            grade = grade_for_accuracy(compute_accuracy(self.pure, judged))
            accuracy_display = int(compute_accuracy(self.pure, judged))
        # 性能：只把「可能出现在屏幕上」的音符放进快照。
        # 密集谱面（如 985 音符）若每帧为全部音符建对象，单帧就要 8ms+。
        # 窗口 = [now - 已划过余量, now + 提前出现时间]；长键用 tail_time 兜住。
        window_lo = now - _NOTE_RENDER_TAIL_TICK
        window_hi = now + _NOTE_ADVANCE_TICK
        notes = tuple(
            NoteRenderInfo(
                note_id=n.note_id, lane=n.lane, note_type=n.type,
                head_time=n.head_time, tail_time=n.tail_time, visual_state=n.visual_state,
                life_state=n.life_state,
            )
            for n in self.chart_notes
            if n.head_time >= window_lo and n.head_time <= window_hi
            or (n.tail_time is not None and n.tail_time >= window_lo and n.head_time <= window_hi)
        )
        judgments = tuple(
            j for j in self.judgments.values() if j.expire_time > now
        )
        return GameplaySnapshot(
            score=score, grade=grade, health=self.health.value, combo=self.combo.current,
            accuracy=accuracy_display,
            song_time_tick=now, song_total_tick=self.song_total_tick,
            song_title=self.package.meta.title,
            notes=notes, judgments=judgments,
            song_elapsed_tick=now - self.intro_tick,
            overlay=self.overlay_state(),
        )
