"""GameSession：PLAYING 的中心对象，组合判定/血量/得分/连击/音频。

不把所有算法写在一个文件里；判定细节在 judge/input_matcher，数值在 health/score/combo。
"""
from __future__ import annotations

from dataclasses import replace
from typing import Dict, List, Optional, Tuple

from config import CONFIG, ms_to_tick
from content.models import (
    ChartNote, GameResult, Grade, InputEvent, InputType, JudgmentDisplay, JudgmentType,
    LifeState, NoteType, SongPackage, VisualState,
)
from audio.audio_scheduler import AudioScheduler
from audio.voice_allocator import allocate_voices
from core.game_clock import GameClock
from hardware.fpga_link import FpgaLink
from . import judge as judge_mod
from .combo import Combo
from .grade import grade_for_score
from .health import Health
from .input_matcher import InputMatcher, build_units
from .result import build_result
from .score import final_score, weight_of
from .status import status_for


class GameSession:
    PREPARE = "PREPARE"
    PLAYING = "PLAYING"
    PAUSE = "PAUSE"
    ENDED = "ENDED"

    def __init__(self, package: SongPackage, fpga: FpgaLink, clock: GameClock,
                 autoplay: bool = False, start_delay_ms: int = 0) -> None:
        self.package = package
        self.fpga = fpga
        self.clock = clock
        self.autoplay = autoplay
        delay_tick = ms_to_tick(start_delay_ms)

        # 开始前静默 delay_tick：音乐与谱面整体后移，玩家先看到空轨道准备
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
        self.scheduler = AudioScheduler(fpga, self.audio_events)
        self.state = self.PREPARE
        self.health_history: List[Tuple[int, int]] = [(0, CONFIG.JUDGE.START_HEALTH)]
        self._last_health_second = 0
        self.judgments: Dict[int, JudgmentDisplay] = {}
        self.note_by_id: Dict[int, ChartNote] = {n.note_id: n for n in self.chart_notes}
        self.song_total_tick = ms_to_tick(package.total_ms) + delay_tick
        self._end_delay_start_tick: Optional[int] = None
        self.result: Optional[GameResult] = None
        self._prepare_start_ms: Optional[int] = None

    # ---- 生命周期 ----

    def prepare(self) -> None:
        self.fpga.prepare_game()
        self.scheduler.reset()
        # 预装首批音频事件（GameTime=0 起的 3s lookahead）
        self.scheduler.update(0, self._status())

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

    def pause(self, pause_tick: int) -> None:
        """进入暂停：K1~K4 正在 HOLDING 的长键按暂停时刻判定 Tail。"""
        self.fpga.pause_game()
        self.clock.pause()
        self.state = self.PAUSE
        for lane in range(1, 5):
            tail = self.matcher.active_tail(lane)
            if tail is not None and tail.judgment_state is None:
                self._apply_tail_result(tail, judge_mod.judge_tail(pause_tick, tail.target_time))

    def resume(self) -> None:
        self.fpga.resume_game()
        self.clock.resume()
        self.state = self.PLAYING

    def stop(self) -> None:
        self.fpga.stop_game()
        self.state = self.ENDED

    # ---- 主更新 ----

    def tick(self) -> None:
        """游戏主循环一步：读 FPGA 输入 + 状态，推进判定与音频。"""
        events, status = self.fpga.poll()
        self.clock.update_system_tick(status.system_tick)
        self.clock.set_game_tick(status.game_tick)
        now = status.game_tick

        if self.autoplay:
            # 自动演奏：所有 Key 在到达 target 时自动 PURE（不读按键、不做判定/扣血）
            self._auto_play(now)
        else:
            for event in sorted(events, key=lambda e: (e.game_tick, e.sequence)):
                self.process_input(event)
            self._auto_lost(now)

        self._sample_health(now)
        self.scheduler.update(now, status)

        if self.health.value <= 0:
            self.state = self.ENDED
            self.fpga.stop_game()
        elif self._all_resolved() and self._end_delay_start_tick is None and now >= self.song_total_tick:
            self._end_delay_start_tick = now
        elif self._end_delay_start_tick is not None:
            if now - self._end_delay_start_tick >= ms_to_tick(CONFIG.TIMING.SONG_END_DELAY_MS):
                self.state = self.ENDED
                self.fpga.stop_game()

    def _auto_play(self, now: int) -> None:
        """自动演奏：所有已到 target 的 Head/单键和 Tail 立即判 PURE。"""
        for lane in range(1, 5):
            # Head / 单键：按 target 顺序逐个自动 PURE
            while True:
                heads = self.matcher.pending_heads(lane)
                if not heads or heads[0].judgment_state is not None:
                    break
                head = heads[0]
                if head.target_time <= now:
                    self._apply_head_result(head, JudgmentType.PURE, head.target_time)
                else:
                    break
            # Tail：HOLDING 中的长键到 tail 时间自动 PURE
            tail = self.matcher.active_tail(lane)
            if tail is not None and tail.judgment_state is None and tail.target_time <= now:
                self._apply_tail_result(tail, JudgmentType.PURE)

    # ---- 输入判定 ----

    def process_input(self, event: InputEvent) -> None:
        lane = event.key.value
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
                self._apply_tail_result(tail, result)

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

    def _apply_tail_result(self, tail, result: JudgmentType) -> None:
        tail.judgment_state = result
        self.matcher.resolve_tail(tail, result)
        self._record(result)
        note = self.note_by_id.get(tail.note_id)
        if note is not None:
            note.visual_state = VisualState.HIT_REMOVE if result is not JudgmentType.LOST else VisualState.LOST
        # Tail 判定显示用 lane 不变
        self._push_judgment(tail.lane, result, tail.target_time)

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

    def _all_resolved(self) -> bool:
        for lane in range(1, 5):
            if self.matcher.pending_heads(lane):
                return False
            if self.matcher.active_tail(lane) is not None:
                return False
        return True

    def _status(self):
        return self.fpga.poll()[1]

    # ---- 结果 ----

    def finish(self, completed_at: str) -> GameResult:
        score = final_score(self.score_weight, self.total_judgments, self.far > 0 or self.lost > 0)
        status = status_for(
            self.health.value, score, self.pure, self.far, self.lost,
            self.combo.max, self.total_judgments,
        )
        grade = grade_for_score(score)
        result = build_result(
            song_id=self.package.song_id, score=score, grade=grade, status=status,
            pure=self.pure, far=self.far, lost=self.lost,
            max_combo=self.combo.max, health_history=tuple(self.health_history),
            completed_at=completed_at,
        )
        self.result = result
        return result

    # ---- 渲染快照 ----

    def snapshot(self) -> "GameplaySnapshot":
        from render.render_snapshot import GameplaySnapshot, NoteRenderInfo
        now = self.clock.current_game_tick
        score = final_score(self.score_weight, self.total_judgments, self.far > 0 or self.lost > 0)
        grade = grade_for_score(score)
        notes = tuple(
            NoteRenderInfo(
                note_id=n.note_id, lane=n.lane, note_type=n.type,
                head_time=n.head_time, tail_time=n.tail_time, visual_state=n.visual_state,
            )
            for n in self.chart_notes
        )
        judgments = tuple(
            j for j in self.judgments.values() if j.expire_time > now
        )
        return GameplaySnapshot(
            score=score, grade=grade, health=self.health.value, combo=self.combo.current,
            song_time_tick=now, song_total_tick=self.song_total_tick,
            song_title=self.package.meta.title,
            notes=notes, judgments=judgments,
        )
