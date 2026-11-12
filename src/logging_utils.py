"""终端日志：控制台输出 + 按级别着色。

用法：
    from logging_utils import get_logger, setup_logging

    setup_logging()                      # 程序入口调用一次（默认 INFO 级）
    log = get_logger(__name__)           # 各模块取自己的 logger
    log.info("启动完成")
    log.warning("注意")
    log.error("出错了")

所有格式与颜色都集中在本文件顶部的常量里，想改日志长什么样只改这里：
- LOG_FORMAT / DATE_FORMAT / STYLE  输出格式
- LEVEL_COLORS                     各级别颜色（None = 终端默认色）
- LEVEL_NAMES                      级别显示名（CRITICAL 显示为 FATAL）

颜色规则：
- 输出到终端（tty）时按级别着色；输出被重定向/管道时自动关闭颜色。
- info 普通、warning 黄色、error 红色（见 LEVEL_COLORS，可自由改）。
"""
from __future__ import annotations

import logging
import sys

# ===================== 可修改：格式与颜色 =====================

LOG_FORMAT = "[{asctime}] {levelname:<8} {name}: {message}"
DATE_FORMAT = "%H:%M:%S"
STYLE = "{"       # LOG_FORMAT 使用 str.format 风格占位（{asctime} 等）

# 各级别颜色：None=默认色。可用组合如 "red,bold"、"bright_yellow"。
# 前缀 bright_ 为高亮色；后缀 ,bold / ,dim 为粗细。
LEVEL_COLORS = {
    logging.DEBUG: "cyan",
    logging.INFO: None,
    logging.WARNING: "yellow",
    logging.ERROR: "red",
    logging.CRITICAL: "red,bold",
}

# 级别显示名（CRITICAL 显示为 FATAL，与 plan 日志规范一致）
LEVEL_NAMES = {
    logging.CRITICAL: "FATAL",
}

# 第三方库太吵：这些 logger 的最低级别（避免 DEBUG 时被 PIL 等刷屏）
QUIET_LOGGERS = {
    "PIL": logging.INFO,
}

# ===================== 实现（一般无需修改） =====================

FATAL = logging.CRITICAL   # 便捷别名：log.log(FATAL, ...)

_COLOR_CODES = {
    "black": "30", "red": "31", "green": "32", "yellow": "33",
    "blue": "34", "magenta": "35", "cyan": "36", "white": "37",
    "bright_black": "90", "bright_red": "91", "bright_green": "92",
    "bright_yellow": "93", "bright_blue": "94", "bright_magenta": "95",
    "bright_cyan": "96", "bright_white": "97",
}


def _parse_color(spec: str) -> str:
    """把 "red,bold" 之类的描述转成 ANSI 控制序列（如 "31;1"）。"""
    codes = []
    for part in spec.split(","):
        part = part.strip()
        if part == "bold":
            codes.append("1")
        elif part == "dim":
            codes.append("2")
        elif part in _COLOR_CODES:
            codes.append(_COLOR_CODES[part])
    return ";".join(codes) if codes else "0"


def _enable_windows_ansi() -> None:
    """Windows 老控制台默认不解析 ANSI：打开虚拟终端处理（失败静默）。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        for stream in (sys.stdout, sys.stderr):
            handle = kernel32.GetStdHandle(-11 if stream is sys.stdout else -12)
            mode = ctypes.c_uint32()
            if handle and kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)  # VT_PROCESSING
    except Exception:  # noqa: BLE001
        pass


def _colors_active() -> bool:
    """只在真实终端里着色；重定向到文件/管道时输出纯文本（好 grep）。"""
    return bool(getattr(sys.stdout, "isatty", lambda: False)())


class ColorFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__(fmt=LOG_FORMAT, datefmt=DATE_FORMAT, style=STYLE)

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        spec = LEVEL_COLORS.get(record.levelno)
        if not spec or not _colors_active():
            return text
        return f"\x1b[{_parse_color(spec)}m{text}\x1b[0m"


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """初始化根 logger（重复调用会重置 handler，不会叠出重复输出）。"""
    _enable_windows_ansi()
    for name, alias in LEVEL_NAMES.items():
        logging.addLevelName(name, alias)
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(ColorFormatter())
    root.addHandler(handler)
    for name, min_level in QUIET_LOGGERS.items():
        logging.getLogger(name).setLevel(min_level)
    return root


def get_logger(name: str) -> logging.Logger:
    """按模块名取 logger（无需自建 handler，继承根配置）。"""
    return logging.getLogger(name)
