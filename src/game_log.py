"""游戏事件日志：所有运行期日志文案与级别都集中在本文件，便于统一修改。

- 「文案模板」区：每条日志一个模板常量，改措辞直接改模板字符串。
- 「每条日志的级别」区（LOG_LEVELS）：每条日志一个键，值可选
  logging.INFO / logging.DEBUG / logging.WARNING / logging.ERROR，
  想调某条日志的级别只改这里。
- 函数区只负责填参数，不关心措辞与级别。

覆盖：
1. 加载过程（检查 / 歌曲 / 预览计划 / 界面切换加载）
2. 主界面
3. 菜单（选中歌曲 / 预览模式）
4. 关卡（入口 / 前奏 / 休息 / 判定 / 结束原因 / 暂停与选择）
5. 结束展示（胜负 / 得分 / 状态 / 评价）
6. 退出确认
"""
from __future__ import annotations

import logging
from typing import Optional

from logging_utils import get_logger

log = get_logger("game")


def _emit(key: str, template: str, **kwargs) -> None:
    """按 LOG_LEVELS 里登记的级别输出。DEBUG 关闭时先短路（含高频判定日志）。"""
    level = LOG_LEVELS.get(key, logging.DEBUG)
    if level == logging.DEBUG and not log.isEnabledFor(logging.DEBUG):
        return
    log.log(level, template.format(**kwargs))


# ===================== 每条日志的级别（可随意改） =====================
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
    "wipe_close": logging.DEBUG,
    "wipe_open": logging.DEBUG,
    # ---- 主界面 ----
    "title_enter": logging.DEBUG,
    "title_key": logging.DEBUG,
    # ---- 菜单 ----
    "menu_enter": logging.DEBUG,
    "menu_select": logging.DEBUG,
    "menu_confirm": logging.DEBUG,
    "menu_random_pick": logging.DEBUG,
    "menu_exit_hold": logging.DEBUG,
    "preview_mode_point": logging.DEBUG,
    "preview_mode_loop": logging.DEBUG,
    "preview_mode_outro": logging.DEBUG,
    "preview_outro_to_loop": logging.DEBUG,
    # ---- 关卡 ----
    "level_start": logging.DEBUG,
    "intro_start": logging.DEBUG,
    "intro_end": logging.DEBUG,
    "break_start": logging.DEBUG,
    "break_end": logging.DEBUG,
    "judgment": logging.DEBUG,
    "level_end_fail": logging.DEBUG,
    "level_end_chart": logging.DEBUG,
    "pause_enter": logging.DEBUG,
    "pause_choice_continue": logging.DEBUG,
    "pause_choice_replay": logging.DEBUG,
    "pause_choice_menu": logging.DEBUG,
    "outro_takeover": logging.DEBUG,
    "result_return_menu": logging.DEBUG,
    # ---- 结束展示 ----
    "result_pass": logging.DEBUG,
    "result_fail": logging.DEBUG,
    "result_detail": logging.DEBUG,
    # ---- 退出确认 ----
    "exit_enter": logging.DEBUG,
    "exit_armed": logging.DEBUG,
    "exit_return": logging.DEBUG,
    "exit_shutdown": logging.DEBUG,
}


# ===================== 文案模板（可随意改写） =====================

# ---- 加载 ----
MSG_LOAD_BEGIN = "加载：开始加载（后台线程）"
MSG_LOAD_STAGE = "加载：{name}（进度 {pct}%）"
MSG_LOAD_FPGA_OK = "加载：FPGA 自检通过"
MSG_LOAD_FPGA_FAIL = "加载：FPGA 自检失败（PING 无响应）"
MSG_LOAD_GRADE_OK = "加载：成绩记录 grade.json 读取成功"
MSG_LOAD_GRADE_FAIL = "加载：成绩记录读取失败：{error}"
MSG_LOAD_SCAN_DONE = "加载：目录扫描完成，共 {n} 首歌曲"
MSG_LOAD_SONG_OK = "加载：歌曲 {song_id} 有效（音乐 {music} 音符 / 谱面 {chart} 音符 / 休息段 {breaks} 处 / 时长 {seconds}s）"
MSG_LOAD_SONG_ERR = "加载：歌曲 {song_id} 错误：{error}"
MSG_LOAD_PLAN_OK = "加载：预览计划 {song_id} 就绪"
MSG_LOAD_PLAN_BAD = "加载：预览计划 {song_id} 无效（无音乐，不播预览）"
MSG_LOAD_DONE = "加载：全部完成，{n} 首歌曲可用"
MSG_LOAD_CRASH = "加载：后台线程异常：{error}"
MSG_HW_INIT = "加载：硬件初始化 {name}"
MSG_HW_INIT_OK = "加载：硬件初始化 {name} 完成"
MSG_LOAD_LEVEL_PREPARE = "加载：关卡准备 {song_id}（谱面 {chart} 音符 / 判定单元 {units} / 音频事件 {events} / 休息段 {breaks} 处）"
MSG_RESULT_BUILD = "加载：生成结算数据并写入成绩记录"
MSG_RESULT_SHOT = "加载：结算截图已保存 {path}"
MSG_RESULT_SHOT_FAIL = "结算截图保存失败：{error}"

# ---- 过场 ----
MSG_WIPE_CLOSE = "过场：关门（前往 {target}）"
MSG_WIPE_OPEN = "过场：开门（进入 {target}）"

# ---- 主界面 ----
MSG_TITLE_ENTER = "主界面：标题画面（任意键进入菜单）"
MSG_TITLE_KEY = "主界面：按键，前往歌曲菜单"

# ---- 菜单 ----
MSG_MENU_ENTER = "菜单：进入歌曲列表（共 {n} 项，含 RANDOM）"
MSG_MENU_SELECT = "菜单：选中 {index}/{total} {song_id}"
MSG_MENU_CONFIRM = "菜单：确认进入关卡 {song_id}"
MSG_MENU_RANDOM_PICK = "菜单：随机抽到 {song_id}"
MSG_MENU_EXIT_HOLD = "菜单：K5 长按，进入退出确认"

# 预览模式（菜单 / 尾奏接管）
MSG_PREVIEW_MODE_POINT = "菜单：预览音乐 {song_id} 预览点模式（从 {seconds}s 播到曲尾）"
MSG_PREVIEW_MODE_LOOP = "菜单：预览音乐 {song_id} 循环模式（整曲循环）"
MSG_PREVIEW_MODE_OUTRO = "菜单：预览音乐 {song_id} 尾奏模式（续播未播完的尾奏，播完接整曲循环）"
MSG_PREVIEW_OUTRO_TO_LOOP = "菜单：尾奏播完，切换为整曲循环"

# ---- 关卡 ----
MSG_LEVEL_START = "关卡：开始 {song_id} 入口={entry} 前奏={intro} 跳过={skip}ms"
MSG_LEVEL_ENTRY_MENU = "菜单"
MSG_LEVEL_ENTRY_REPLAY = "REPLAY"
MSG_LEVEL_INTRO_YES = "有（{seconds}s 后首个 key 到判定线）"
MSG_LEVEL_INTRO_NO = "无"
MSG_INTRO_START = "关卡：进入前奏，倒计时 {seconds}s"
MSG_INTRO_END = "关卡：前奏结束，首个 key 到达判定线"
MSG_BREAK_START = "关卡：进入中场休息，时长 {seconds}s"
MSG_BREAK_END = "关卡：中场休息结束"
MSG_JUDGE_HEAD = "关卡：判定 短键 车道{lane} {result} 延迟 {delta}ms {cause}"
MSG_JUDGE_HEAD_LONG = "关卡：判定 长键头 车道{lane} {result} 延迟 {delta}ms {cause}"
MSG_JUDGE_TAIL = "关卡：判定 长键尾 车道{lane} {result} 延迟 {delta}ms {cause}"
CAUSE_LABELS = {
    "early": "（Early 按早了）",
    "late": "（Late 按晚了）",
    "ok": "（OK 正好）",
    "miss": "（错过，无输入）",
}
MSG_LEVEL_END_FAIL = "关卡：结束原因=血条归零（音乐立即停止）"
MSG_LEVEL_END_CHART = "关卡：结束原因=谱面完成（尾奏继续播放 {seconds}s 后进结算）"
MSG_PAUSE_ENTER = "关卡：进入暂停（K5 长按，游戏时钟冻结）"
MSG_PAUSE_CHOICE_CONTINUE = "关卡：暂停选择=继续游戏"
MSG_PAUSE_CHOICE_REPLAY = "关卡：暂停选择=重玩（跳过前奏）"
MSG_PAUSE_CHOICE_MENU = "关卡：暂停选择=退出到菜单（音乐续播为预览）"
MSG_OUTRO_TAKEOVER = "关卡：尾奏 {seconds}s，跨结算门续播"
MSG_RESULT_RETURN_MENU = "结算：K5 返回菜单（尾奏未播完，预览接管续播）"

# ---- 结束展示 ----
MSG_RESULT_PASS = "结算：通关成功 {song_id} 得分={score} 状态={status} 评价={grade}"
MSG_RESULT_FAIL = "结算：通关失败 {song_id} 得分={score} 状态={status} 评价={grade}"
MSG_RESULT_DETAIL = "结算：PURE={pure} FAR={far} LOST={lost} 最大连击={combo} 精度={accuracy}% 终血量={health}"

# ---- 退出确认 ----
MSG_EXIT_ENTER = "退出确认：进入确认界面（开门后 1s 内按键无效）"
MSG_EXIT_ARMED = "退出确认：可以操作了（K1~K4 返回，K5 确认退出）"
MSG_EXIT_RETURN = "退出确认：K1~K4 返回游戏"
MSG_EXIT_SHUTDOWN = "退出确认：K5 确认退出，关门后结束程序"


# ===================== 函数（不改文案与级别，只填参数） =====================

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
    if kind == "head_long":
        template = MSG_JUDGE_HEAD_LONG
    elif kind == "tail":
        template = MSG_JUDGE_TAIL
    else:
        template = MSG_JUDGE_HEAD
    delta_s = f"{delta:+d}" if delta is not None else "--"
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
