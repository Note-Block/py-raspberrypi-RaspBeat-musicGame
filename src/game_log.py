"""游戏事件日志:所有运行期日志文案与级别都集中在本文件，便于统一修改。

- 「文案模板」区:每条日志一个模板常量，改措辞直接改模板字符串。
- 「每条日志的级别」区(LOG_LEVELS):每条日志一个键，值可选
  logging.INFO / logging.DEBUG / logging.WARNING / logging.ERROR，
  想调某条日志的级别只改这里。
- 函数区只负责填参数，不关心措辞与级别。

覆盖:
1. 加载过程(检查 / 歌曲 / 预览计划 / 界面切换加载)
2. 主界面
3. 菜单(选中歌曲 / 预览模式)
4. 关卡(入口 / 前奏 / 休息 / 判定 / 结束原因 / 暂停与选择)
5. 结束展示(胜负 / 得分 / 状态 / 评价)
6. 退出确认
"""
from __future__ import annotations

import logging
from typing import Optional

from logging_utils import get_logger

log = get_logger("game")


def _emit(key: str, template: str, **kwargs) -> None:
    """按 LOG_LEVELS 里登记的级别输出。DEBUG 关闭时先短路(含高频判定日志)。"""
    level = LOG_LEVELS.get(key, logging.DEBUG)
    if level == logging.DEBUG and not log.isEnabledFor(logging.DEBUG):
        return
    log.log(level, template.format(**kwargs))


# ===================== 每条日志的级别(可随意改) =====================
# logging.INFO=加载/常规信息，logging.DEBUG=操作细节，logging.ERROR=错误

LOG_LEVELS = {
    # ---- 加载 ----
    "load_begin": logging.INFO,
    "load_stage": logging.INFO,
    "hw_init": logging.INFO,
    "hw_init_ok": logging.INFO,
    "load_fpga_ok": logging.INFO,
    "load_fpga_fail": logging.ERROR,
    "load_grade_ok": logging.INFO,
    "load_grade_fail": logging.ERROR,
    "load_scan_done": logging.INFO,
    "load_song_ok": logging.INFO,
    "load_song_err": logging.ERROR,
    "load_plan_ok": logging.INFO,
    "load_plan_bad": logging.ERROR,
    "load_done": logging.INFO,
    "load_crash": logging.ERROR,
    "level_prepare": logging.INFO,
    "result_build": logging.INFO,
    "result_shot": logging.INFO,
    "result_shot_fail": logging.ERROR,
    # ---- 过场 ----
    "wipe_close": logging.INFO,
    "wipe_open": logging.INFO,
    # ---- 主界面 ----
    "title_enter": logging.INFO,
    "title_key": logging.INFO,
    # ---- 菜单 ----
    "menu_enter": logging.INFO,
    "menu_select": logging.DEBUG,
    "menu_confirm": logging.DEBUG,
    "menu_random_pick": logging.INFO,
    "menu_exit_hold": logging.DEBUG,
    "preview_mode_point": logging.DEBUG,
    "preview_mode_loop": logging.DEBUG,
    "preview_mode_outro": logging.DEBUG,
    "preview_outro_to_loop": logging.DEBUG,
    # ---- 关卡 ----
    "level_start": logging.INFO,
    "intro_start": logging.INFO,
    "intro_end": logging.INFO,
    "break_start": logging.INFO,
    "break_end": logging.INFO,
    "judgment": logging.DEBUG,
    "level_end_fail": logging.INFO,
    "level_end_chart": logging.INFO,
    "pause_enter": logging.INFO,
    "pause_choice_continue": logging.INFO,
    "pause_choice_replay": logging.INFO,
    "pause_choice_menu": logging.INFO,
    "outro_takeover": logging.DEBUG,
    "result_return_menu": logging.INFO,
    # ---- 结束展示 ----
    "result_pass": logging.INFO,
    "result_fail": logging.INFO,
    "result_detail": logging.INFO,
    # ---- 退出确认 ----
    "exit_enter": logging.INFO,
    "exit_armed": logging.INFO,
    "exit_return": logging.INFO,
    "exit_shutdown": logging.INFO,
}


# ===================== 文案模板(可随意改写) =====================

# ---- 加载 ----
MSG_LOAD_BEGIN = "LOAD: Start Load"
MSG_LOAD_STAGE = "LOAD:{name} {pct}%"
MSG_LOAD_FPGA_OK = "LOAD:FPGA Pass"
MSG_LOAD_FPGA_FAIL = "LOAD:FPGA Ping request timed out"
MSG_LOAD_GRADE_OK = "LOAD:grade.json loaded successfully"
MSG_LOAD_GRADE_FAIL = "LOAD:grade.json failed to load: {error}"
MSG_LOAD_SCAN_DONE = "LOAD:Scan completed, {n} songs found"

MSG_LOAD_SONG_OK = "LOAD:Song {song_id}:Music {music} note , Map {chart} Key / Rest {breaks} / Time {seconds}s)"
MSG_LOAD_SONG_ERR = "LOAD:Song {song_id}:Error:{error}"

MSG_LOAD_PLAN_OK = "LOAD:Preview plan {song_id} is ready"
MSG_LOAD_PLAN_BAD = "LOAD:Preview plan {song_id} is bad, no music, no preview"
MSG_LOAD_DONE = "LOAD:All completed, {n} songs OK"
MSG_LOAD_CRASH = "LOAD:Background thread Error:{error}"
MSG_HW_INIT = "LOAD:Hardware {name}"
MSG_HW_INIT_OK = "LOAD:Hardware {name} completed"

MSG_LOAD_LEVEL_PREPARE = "LOAD:Level Ready {song_id}: Map {chart} Key , Judge {units} , AudioEvent {events} , Rest {breaks} "

MSG_RESULT_BUILD = "LOAD:Build and save grade data"
MSG_RESULT_SHOT = "LOAD:grade screenshot saved {path}"
MSG_RESULT_SHOT_FAIL = "LOAD:Failed to save grade screenshot:{error}"

# ---- 过场 ----
MSG_WIPE_CLOSE = "Wipe: Closing door: Go to {target}"
MSG_WIPE_OPEN = "Wipe: Opening door: entering {target}"

# ---- 主界面 ----
MSG_TITLE_ENTER = "Main Menu: Title Screen"
MSG_TITLE_KEY = "Main Menu: Key pressed, navigating to song menu"

# ---- 菜单 ----
MSG_MENU_ENTER = "Menu: Enter menu, {n} songs OK has RANDOM" 
MSG_MENU_SELECT = "Menu: Selected {index}/{total} {song_id}"
MSG_MENU_CONFIRM = "Menu: Entering level {song_id}"
MSG_MENU_RANDOM_PICK = "Menu: RANDOM to {song_id}"
MSG_MENU_EXIT_HOLD = "Menu: Hold K5 to exit"

# 预览模式(菜单 / 尾奏接管)
MSG_PREVIEW_MODE_POINT = "Menu: Previewing {song_id} in point mode. From {seconds}s to the end"
MSG_PREVIEW_MODE_LOOP = "Menu: Previewing {song_id} in loop mode."
MSG_PREVIEW_MODE_OUTRO = "Menu: Previewing {song_id} in outro mode."
MSG_PREVIEW_OUTRO_TO_LOOP = "Menu: Outro finished, switching to song loop"

# ---- 关卡 ----
MSG_LEVEL_START = "Level: Starting {song_id} Entry={entry} Intro={intro} Skip={skip}ms"
MSG_LEVEL_ENTRY_MENU = "Menu"
MSG_LEVEL_ENTRY_REPLAY = "REPLAY"
MSG_LEVEL_INTRO_YES = "{seconds}s to first key"
MSG_LEVEL_INTRO_NO = "None"
MSG_INTRO_START = "Level: Intro {seconds}s"
MSG_INTRO_END = "Level: Intro finished"
MSG_BREAK_START = "Level: Halftime break {seconds}s"
MSG_BREAK_END = "Level: Halftime break finished"
MSG_JUDGE_HEAD = "Level: Judging: Short[ | ] K{lane} {result} {cause} {delta}ms"
MSG_JUDGE_HEAD_LONG = "Level: Judging: LongH[|__] K{lane} {result} {cause} {delta}ms"
MSG_JUDGE_TAIL = "Level: Judging: LongT[__|] K{lane} {result} {cause} {delta}ms"
CAUSE_LABELS = {
    # 定宽 5 字符（尾部空格补齐），保证判定输出各列对齐；延迟在最后，不参与对齐
    "early": "Early",
    "late": "Late ",
    "ok": "OK   ",
    "miss": "Miss ",
}

MSG_LEVEL_END_FAIL = "Level: Level failed"
MSG_LEVEL_END_CHART = "Level: Level success. Outro {seconds}s"
MSG_PAUSE_ENTER = "Level: Level Pause"
MSG_PAUSE_CHOICE_CONTINUE = "Level: Pause: Continue game"
MSG_PAUSE_CHOICE_REPLAY = "Level: Pause: Replay"
MSG_PAUSE_CHOICE_MENU = "Level: Pause: Exit to menu"
MSG_OUTRO_TAKEOVER = "Level: Outro {seconds}s"
MSG_RESULT_RETURN_MENU = "Results: K5 to exit"

# ---- 结束展示 ----
MSG_RESULT_PASS = "Results: Success {song_id} Score={score} Status={status} Grade={grade}"
MSG_RESULT_FAIL = "Results: Failed {song_id} Score={score} Status={status} Grade={grade}"
MSG_RESULT_DETAIL = "Results: PURE={pure} FAR={far} LOST={lost} Max Combo={combo} Accuracy={accuracy}% Final Health={health}"

# ---- 退出确认 ----
MSG_EXIT_ENTER = "Exit Confirmation: Confirm exit?"
MSG_EXIT_ARMED = "Exit Confirmation: Keys enabled. K1~K4 to return, K5 to confirm exit"
MSG_EXIT_RETURN = "Exit Confirmation: Return to game"
MSG_EXIT_SHUTDOWN = "Exit Confirmation: Exit"


# ===================== 函数(不改文案与级别，只填参数) =====================

def log_load_begin() -> None:
    _emit("load_begin", MSG_LOAD_BEGIN)


def log_load_stage(name: str, pct: int) -> None:
    _emit("load_stage", MSG_LOAD_STAGE, name=name, pct=pct)


def log_hw_init(name: str) -> None:
    _emit("hw_init", MSG_HW_INIT, name=name)


def log_hw_init_ok(name: str) -> None:
    _emit("hw_init_ok", MSG_HW_INIT_OK, name=name)


def log_load_fpga(ok: bool) -> None:
    if ok:
        _emit("load_fpga_ok", MSG_LOAD_FPGA_OK)
    else:
        _emit("load_fpga_fail", MSG_LOAD_FPGA_FAIL)


def log_load_grade(ok: bool, error: str = "") -> None:
    if ok:
        _emit("load_grade_ok", MSG_LOAD_GRADE_OK)
    else:
        _emit("load_grade_fail", MSG_LOAD_GRADE_FAIL, error=error)


def log_load_scan_done(n: int) -> None:
    _emit("load_scan_done", MSG_LOAD_SCAN_DONE, n=n)


def log_load_song(song_id: str, music: int, chart: int, breaks: int, seconds: float) -> None:
    _emit("load_song_ok", MSG_LOAD_SONG_OK, song_id=song_id, music=music,
          chart=chart, breaks=breaks, seconds=seconds)


def log_load_song_error(song_id: str, error: str) -> None:
    _emit("load_song_err", MSG_LOAD_SONG_ERR, song_id=song_id, error=error)


def log_load_plan(song_id: str, ok: bool) -> None:
    if ok:
        _emit("load_plan_ok", MSG_LOAD_PLAN_OK, song_id=song_id)
    else:
        _emit("load_plan_bad", MSG_LOAD_PLAN_BAD, song_id=song_id)


def log_load_done(n: int) -> None:
    _emit("load_done", MSG_LOAD_DONE, n=n)


def log_load_crash(error: str) -> None:
    _emit("load_crash", MSG_LOAD_CRASH, error=error)


def log_level_prepare(song_id: str, chart: int, units: int, events: int,
                      breaks: int) -> None:
    _emit("level_prepare", MSG_LOAD_LEVEL_PREPARE, song_id=song_id, chart=chart,
          units=units, events=events, breaks=breaks)


def log_result_build() -> None:
    _emit("result_build", MSG_RESULT_BUILD)


def log_result_shot(path) -> None:
    _emit("result_shot", MSG_RESULT_SHOT, path=path)


def log_result_shot_fail(error: str) -> None:
    _emit("result_shot_fail", MSG_RESULT_SHOT_FAIL, error=error)


def log_wipe_close(target: str) -> None:
    _emit("wipe_close", MSG_WIPE_CLOSE, target=target)


def log_wipe_open(target: str) -> None:
    _emit("wipe_open", MSG_WIPE_OPEN, target=target)


def log_title_enter() -> None:
    _emit("title_enter", MSG_TITLE_ENTER)


def log_title_key() -> None:
    _emit("title_key", MSG_TITLE_KEY)


def log_menu_enter(n: int) -> None:
    _emit("menu_enter", MSG_MENU_ENTER, n=n)


def log_menu_select(index: int, total: int, song_id: str) -> None:
    _emit("menu_select", MSG_MENU_SELECT, index=index, total=total, song_id=song_id)


def log_menu_confirm(song_id: str) -> None:
    _emit("menu_confirm", MSG_MENU_CONFIRM, song_id=song_id)


def log_menu_random_pick(song_id: str) -> None:
    _emit("menu_random_pick", MSG_MENU_RANDOM_PICK, song_id=song_id)


def log_menu_exit_hold() -> None:
    _emit("menu_exit_hold", MSG_MENU_EXIT_HOLD)


def log_preview_mode_point(song_id: str, seconds: float) -> None:
    _emit("preview_mode_point", MSG_PREVIEW_MODE_POINT, song_id=song_id, seconds=seconds)


def log_preview_mode_loop(song_id: str) -> None:
    _emit("preview_mode_loop", MSG_PREVIEW_MODE_LOOP, song_id=song_id)


def log_preview_mode_outro(song_id: str) -> None:
    _emit("preview_mode_outro", MSG_PREVIEW_MODE_OUTRO, song_id=song_id)


def log_preview_outro_to_loop() -> None:
    _emit("preview_outro_to_loop", MSG_PREVIEW_OUTRO_TO_LOOP)


def log_level_start(song_id: str, replay: bool, has_intro: bool,
                    intro_seconds: float, skip_ms: int) -> None:
    intro = (MSG_LEVEL_INTRO_YES if has_intro else MSG_LEVEL_INTRO_NO).format(
        seconds=int(round(intro_seconds)))
    _emit("level_start", MSG_LEVEL_START, song_id=song_id,
          entry=MSG_LEVEL_ENTRY_REPLAY if replay else MSG_LEVEL_ENTRY_MENU,
          intro=intro, skip=skip_ms)


def log_intro_start(seconds: int) -> None:
    _emit("intro_start", MSG_INTRO_START, seconds=seconds)


def log_intro_end() -> None:
    _emit("intro_end", MSG_INTRO_END)


def log_break_start(seconds: int) -> None:
    _emit("break_start", MSG_BREAK_START, seconds=seconds)


def log_break_end() -> None:
    _emit("break_end", MSG_BREAK_END)


def log_judgment(kind: str, lane: int, result: str, delta: Optional[int],
                 cause: str) -> None:
    # 为lane绘制图形
    if lane == 1:
        lane = "1[_---]"
    elif lane == 2:
        lane = "2[-_--]"
    elif lane == 3:
        lane = "3[--_-]"
    elif lane == 4:
        lane = "4[---_]"
    else:
        lane = f"{lane}[????]"

    # 重命名result
    if result == "FAR":
        result = "FAR "

    if kind == "head_long":
        template = MSG_JUDGE_HEAD_LONG
    elif kind == "tail":
        template = MSG_JUDGE_TAIL
    else:
        template = MSG_JUDGE_HEAD
    delta_s = f"{delta:+d}" if delta is not None else "--"
    # cause 是键（early/late/ok/miss），由 CAUSE_LABELS 映射为显示名
    cause_s = CAUSE_LABELS.get(cause, cause)
    _emit("judgment", template, lane=lane, result=result, delta=delta_s, cause=cause_s)


def log_level_end_fail() -> None:
    _emit("level_end_fail", MSG_LEVEL_END_FAIL)


def log_level_end_chart(outro_seconds: int) -> None:
    _emit("level_end_chart", MSG_LEVEL_END_CHART, seconds=outro_seconds)


def log_pause_enter() -> None:
    _emit("pause_enter", MSG_PAUSE_ENTER)


def log_pause_choice_continue() -> None:
    _emit("pause_choice_continue", MSG_PAUSE_CHOICE_CONTINUE)


def log_pause_choice_replay() -> None:
    _emit("pause_choice_replay", MSG_PAUSE_CHOICE_REPLAY)


def log_pause_choice_menu() -> None:
    _emit("pause_choice_menu", MSG_PAUSE_CHOICE_MENU)


def log_outro_takeover(seconds: int) -> None:
    _emit("outro_takeover", MSG_OUTRO_TAKEOVER, seconds=seconds)


def log_result_return_menu() -> None:
    _emit("result_return_menu", MSG_RESULT_RETURN_MENU)


def log_result(result) -> None:
    if result.status.value == "L":
        _emit("result_fail", MSG_RESULT_FAIL, song_id=result.song_id,
              score=result.score, status=result.status.value, grade=result.grade.value)
    else:
        _emit("result_pass", MSG_RESULT_PASS, song_id=result.song_id,
              score=result.score, status=result.status.value, grade=result.grade.value)
    health = result.health_history[-1][1] if result.health_history else 0
    _emit("result_detail", MSG_RESULT_DETAIL, pure=result.pure, far=result.far,
          lost=result.lost, combo=result.max_combo,
          accuracy=f"{result.accuracy:.1f}", health=health)


def log_exit_enter() -> None:
    _emit("exit_enter", MSG_EXIT_ENTER)


def log_exit_armed() -> None:
    _emit("exit_armed", MSG_EXIT_ARMED)


def log_exit_return() -> None:
    _emit("exit_return", MSG_EXIT_RETURN)


def log_exit_shutdown() -> None:
    _emit("exit_shutdown", MSG_EXIT_SHUTDOWN)
