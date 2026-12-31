"""RaspBeat 集中配置。

只存配置，不实现业务逻辑。所有固定数值集中在此，业务代码不得散落魔法数字。

UI 坐标均为文档规定的 1-based、左下角为原点的逻辑坐标；
framebuffer 层负责唯一一次转换（见 render/framebuffer.py）。
"""
from __future__ import annotations

from pathlib import Path

# 项目根目录 = src/ 的上一级
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class _Hardware:
    """硬件参数。"""
    # I2C 屏幕
    DISPLAY_I2C_BUS = 1
    DISPLAY_I2C_ADDRESS = 0x3C          # 实测 i2cdetect -y 1 探测到 0x3C
    DISPLAY_CONTROLLER = "SSD1306"      # 控制器型号：SSD1306 / SH1106
    DISPLAY_I2C_CLOCK_HZ = 400000
    # SPI（Pi 主 / FPGA 从）
    SPI_BUS = 0
    SPI_DEVICE = 0                       # CE0
    SPI_SPEED_HZ = 2000000               # bring-up 2 MHz，稳定后可提升
    SPI_MODE = 0                         # CPOL=0, CPHA=0
    # FPGA
    FPGA_RESET_TIMEOUT_MS = 1000
    FPGA_POLL_INTERVAL_MS = 2            # 无 IRQ，轮询周期 1~2ms
    # 输入
    KEY_ACTIVE_LEVEL = "HIGH"            # 共阳键盘按下为 HIGH；可改为 LOW
    K5_ACTIVE_LEVEL = "HIGH"             # 触摸传感器实际电平需实测，保留可配置
    KEY_DEBOUNCE_MS = 5


class _Timing:
    """时间参数。1 Game Tick = 100 us。"""
    GAME_TICK_US = 100
    TICKS_PER_SEC = 10000

    PREPARE_MS = 3000
    NOTE_ADVANCE_MS = 3200        # 下落速度，提前多少 ms
    AUDIO_MAX_EVENTS_PER_FRAME = 128   # 单帧最多下发的音频事件数（防爆量/防 FPGA FIFO 溢出）
    OUTRO_WAIT_MS = 1000          # 最后一个 key 判定完成后再等待 1s 进入结束展示
    START_DELAY_MS = 1000           # 关卡开始后静默时长
    # 前奏（负时间）：第一个 key 到达判定线的时间（含 START_DELAY）
    INTRO_KEY_THRESHOLD_MS = 4000   # 前 4s 内就有 key -> 无前奏（不遮盖）
    REPLAY_INTRO_REMAIN_MS = 3000   # REPLAY 跳到「前奏还剩 3s」的位置
    BREAK_FADE_MS = 1000            # 休息倒计时淡入/淡出动画时长
    BREAK_FADE_SHIFT_PX = 22        # 淡出向下移动的像素数（整张遮盖出屏）
    BREAK_FADE_EASING = "CUBIC_OUT"

    TITLE_FLASH_PERIOD_MS = 500
    TITLE_FLASH_ON_MS = 300

    PREVIEW_DELAY_MS = 200
    PREVIEW_SWITCH_DEBOUNCE_MS = 200   # 切歌防抖：选中稳定这么久才换预览（期间继续播旧歌）
    LOADING_HOLD_MS = 300              # 进度条到 100% 后静止的时长
    LOADING_BAR_TWEEN_MS = 250         # 进度条显示值动画时长（CUBIC_OUT）
    PAUSE_HOLD_MS = 50
    MENU_EXIT_HOLD_MS = 200
    EXIT_CONFIRM_ARM_DELAY_MS = 1000  # 确认退出界面开门后按键无效时长（K1~K5）
    RESULT_RETURN_DELAY_MS = 3000    # 结算界面等待后按 K5 返回
    JUDGMENT_DISPLAY_MS = 200

    MARQUEE_IDLE_MS = 1000
    MARQUEE_STEP_MS = 500

    AUDIO_LOOKAHEAD_HIGH_MS = 3000
    AUDIO_LOOKAHEAD_LOW_MS = 1500


class _Door:
    #滑动门过场
    DURATION_MS = 1000              # 开关门动画时长
    EASING_OPEN = "QUINTIC_IN"     # 打开：慢变快
    EASING_CLOSE = "QUINTIC_OUT"   # 关闭：快变慢
    OPEN_OFFSET_L_PX = 85          # 左门打开时向左移出距离
    OPEN_OFFSET_R_PX = 65          # 右门打开时向右移出距离


class _Judge:
    """判定 / 成绩参数。"""
    PURE_WINDOW_MS = 80
    FAR_WINDOW_MS = 200
    TOO_EARLY_IGNORE_MS = 220

    START_HEALTH = 60
    PURE_HEALTH = 2
    FAR_HEALTH = 1
    LOST_HEALTH = -10
    HEALTH_MIN = 0
    HEALTH_MAX = 100

    FULL_SCORE = 1000


class _Midi:
    """MIDI / 谱面解析规则（见 docs/SPEC_CHANGES.md SC-4）。"""
    # 通过 track name 末尾数字解析 FL channel ID：
    #   "3x Osc 1" -> 1（音乐）；"3x Osc 10" -> 10（单键）；"3x Osc 11" -> 11（长键）
    MUSIC_CHANNELS = frozenset({1, 2, 3, 4, 5})
    CHART_SINGLE_CHANNEL = 10
    CHART_LONG_CHANNEL = 11
    BREAK_CHANNEL = 9                    # track9：中场休息控制轨（音符首尾=休息起止）
    BREAK_MIN_MS = 3000                  # 休息最短时长（淡入1s+淡出1s 不重叠）
    CHART_NOTE_PITCHES = frozenset({10, 11, 12, 13})
    # 谱面音高 -> lane（10->T4, 11->T3, 12->T2, 13->T1）
    PITCH_TO_LANE = {10: 4, 11: 3, 12: 2, 13: 1}
    DEFAULT_TEMPO_US = 500000          # MIDI 标准默认 120 BPM
    # FL Studio 导出的 MIDI 比标准低 8 度，音乐音符统一上移 12 个半音补偿
    # （仅作用于音乐音符；谱面音符 10/11/12/13 不受影响）
    OCTAVE_SHIFT = 12


class _Render:
    """渲染参数。"""
    DISPLAY_FPS = 30
    FRAMEBUFFER_W = 128
    FRAMEBUFFER_H = 64

    # 透视几何：L1~L5（1-based 左下角逻辑坐标）
    LANE_LINES = {
        "L1": ((1, 1), (64, 64)),
        "L2": ((33, 1), (64, 64)),
        "L3": ((64, 1), (65, 64)),   # 2px 中心线
        "L4": ((96, 1), (65, 64)),
        "L5": ((128, 1), (65, 64)),
    }
    JUDGE_LINE_Y = 10
    JUDGE_LINE_X1 = 10
    JUDGE_LINE_X2 = 119

    NOTE_LENGTH_AT_JUDGE_PX = 4     # 短键在判定线处的视觉厚度
    NOTE_LENGTH_AT_VANISH_PX = 1
    # 下落速度曲线（近快远慢）：LINEAR=匀速；QUADRATIC_IN=u²；CUBIC_IN=u³；
    # QUARTIC_IN=u⁴；QUINTIC_IN=u⁵；也可用 POWER_<n> 任意次幂（如 POWER_6）
    NOTE_EASING = "POWER_12"

    LOADING_BAR_EASING = "CUBIC_OUT"   # 进度条动画缓动（三次减速）

    # 判定显示字符串
    JUDGMENT_TEXT = {
        "PURE": "PURE",
        "FAR": "FAR",
        "LOST": "LOST",
    }


class _Ui:
    """界面坐标（1-based 左下角逻辑坐标）。"""
    # 加载画面
    LOADING_TITLE_POS = (42, 29)
    LOADBAR_FRAME_POS = (1, 1)
    LOADBAR_FILL_100_P1 = (2, 2)
    LOADBAR_FILL_100_P2 = (127, 4)

    # 标题画面
    TITLE_IMG_POS = (1, 1)
    PRESS_ANY_KEY_POS = (1, 1)

    # 歌曲选择
    SELECT_COVER_POS = (3, 15)
    SELECT_COVER_FRAME_POS = (2, 14)
    SELECT_SONG_NAME_POS = (2, 9)
    SELECT_ARTIST_POS = (2, 3)
    SELECT_CHART_AUTHOR_POS = (53, 63)   # 旋转 90°
    SELECT_BPM_POS = (59, 63)            # 旋转 90°
    SELECT_LIST_TOP_RIGHT = (1, 1)       # 屏幕右上角参考
    SELECT_LIST_VISIBLE = 8
    SELECT_LIST_CURRENT_INDEX = 4         # 0-based，中间第 5 个
    SELECT_LIST_BAR_W = 64
    SELECT_LIST_BAR_H = 9
    SELECT_LIST_CURRENT_OFFSET_X = 5
    SELECT_LIST_SCROLL_PX = 8
    SELECT_LIST_SCROLL_MS = 500           # 列表滚动动画时长（每栏 8px，QUINTIC_OUT）
    # 列表栏内文本（相对当前栏左下角）
    SELECT_ITEM_NAME_POS = (2, 3)
    SELECT_ITEM_SCORE_POS = (34, 2)
    SELECT_ITEM_STATUS_POS = (51, 2)
    SELECT_ITEM_GRADE_POS = (57, 2)

    # 文本显示槽位（字符数）
    SELECT_TITLE_MAX_CHARS = 12
    SELECT_ARTIST_MAX_CHARS = 9
    SELECT_CHART_AUTHOR_MAX_CHARS = 9
    SELECT_BPM_MAX_CHARS = 5
    SELECT_ITEM_NAME_MAX_CHARS = 7
    GAME_TITLE_MAX_CHARS = 7
    RESULT_TITLE_MAX_CHARS = 16

    # 游戏画面
    GAME_HEALTH_FRAME_POS = (1, 61)
    GAME_HEALTH_FILL_100_P1 = (2, 62)
    GAME_HEALTH_FILL_100_P2 = (49, 63)
    GAME_GRADE_POS = (2, 55)
    GAME_SCORE_POS = (10, 55)
    GAME_ACCURACY_POS = (28, 55)     # 准确率（分数右侧隔 1px；分数固定 4 位宽 12px）
    GAME_COMBO_POS = (2, 49)
    GAME_SONG_TIME_FRAME_POS = (74, 61)      # 歌曲进度条外框（左下角）
    GAME_SONG_TIME_FILL_100_P1 = (80, 62)    # 进度条内部 48×2 实心填充
    GAME_SONG_TIME_FILL_100_P2 = (127, 63)
    GAME_SONG_TIME_POS = (2, 6)          # 右上角参考系
    GAME_TITLE_POS = (2, 12)             # 右上角参考系
    JUDGMENT_POS = {1: (11, 3), 2: (43, 3), 3: (72, 3), 4: (103, 3)}

    # 休息倒计时（遮盖图像左下角为参考系；动画时整体随遮盖移动）
    BREAK_DIGIT_TENS_POS = (59, 8)       # 十位（scoreNumFont）
    BREAK_DIGIT_ONES_POS = (66, 8)       # 个位
    BREAK_BAR_100_P1 = (1, 3)            # 条形 100%：满宽
    BREAK_BAR_100_P2 = (128, 5)
    BREAK_BAR_0_P1 = (64, 3)             # 条形 0%：中间消失
    BREAK_BAR_0_P2 = (65, 5)

    # 暂停
    PAUSE_BG_P1 = (1, 54)
    PAUSE_BG_P2 = (128, 10)
    PAUSE_DIVIDER_Y = 38
    PAUSE_TITLE_POS = (48, 44)
    PAUSE_OPTION_POS = (44, 16)
    PAUSE_ARROW_POS = {"CONTINUE": (35, 30), "REPLAY": (35, 23), "BACK_TO_MENU": (35, 16)}

    # 结束展示
    RESULT_HEALTH_FRAME_POS = (61, 1)     # 血条框+曲线框二合一外框（左下角）
    RESULT_COVER_FRAME_POS = (2, 14)
    RESULT_COVER_POS = (3, 15)
    RESULT_TITLE_POS = (64, 59)
    RESULT_ARTIST_POS = (2, 8)
    RESULT_BPM_POS = (2, 2)
    RESULT_CHART_AUTHOR_POS = (54, 62)   # 旋转 90°，左上角
    RESULT_GRADE_POS = (64, 40)
    RESULT_SCORE_POS = (72, 40)
    RESULT_STATUS_POS = (97, 40)
    RESULT_HEALTH_BAR_100_P1 = (79, 53)  # 血量条 48×3 棋盘填充
    RESULT_HEALTH_BAR_100_P2 = (127, 55)
    RESULT_HEALTH_CHART_P1 = (64, 20)    # 血量历史曲线区域
    RESULT_HEALTH_CHART_P2 = (126, 36)
    RESULT_STATS_COL1_TOP_LEFT = (64, 16)
    RESULT_STATS_COL2_TOP_LEFT = (100, 16)

    # 确认退出
    EXIT_TITLE_POS = (1, 1)
    EXIT_PRESS_KEY_POS = (1, 1)


class _Fonts:
    """字体资源。"""
    FONT_3X4_DIR = PROJECT_ROOT / "res" / "font" / "3x4Font"
    FONT_BIG_DIR = PROJECT_ROOT / "res" / "font" / "BigFont"
    FONT_SCORE_BIG_DIR = PROJECT_ROOT / "res" / "font" / "scoreBigFont"
    FONT_SCORE_NUM_DIR = PROJECT_ROOT / "res" / "font" / "scoreNumFont"

    FONT_3X4_W = 3
    FONT_3X4_H = 4
    FONT_BIG_W = 5
    FONT_BIG_H = 5
    FONT_SCORE_BIG_W = 11
    FONT_SCORE_BIG_H = 14
    FONT_SCORE_NUM_W = 5
    FONT_SCORE_NUM_H = 9

    FONT_3X4_CHARS = (
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789,.-_:/%?!"
    )
    FONT_BIG_CHARS = "PFCLSABCD"
    FONT_SCORE_BIG_CHARS = "ABCD"
    FONT_SCORE_NUM_CHARS = "0123456789"

    GLYPH_SPACING_PX = 1

    # 特殊字符无法直接作为文件名（如 : ? / 在 Windows 非法），用安全名映射
    CHAR_FILENAME = {
        ",": "comma",
        ".": "dot",
        "-": "hyphen",
        "_": "underscore",
        ":": "colon",
        "/": "slash",
        "%": "percent",
        "?": "question",
        "!": "excl",
    }


class _Paths:
    """资源路径。"""
    SONG_DIR = PROJECT_ROOT / "song"
    MID_DIR = PROJECT_ROOT / "mid"              # -playMusic 的独立 MIDI 目录
    RES_DIR = PROJECT_ROOT / "res"
    GRADE_FILE = PROJECT_ROOT / "grade.json"

    LOAD_IMG = RES_DIR / "load" / "loadImg.png"
    LOAD_BAR = RES_DIR / "load" / "loadbar.png"

    TITLE_IMG = RES_DIR / "title" / "title.png"
    PRESS_ANY_KEY = RES_DIR / "title" / "pressAnyKey.png"
    TITLE_MUSIC = RES_DIR / "title" / "titleMusic.mid"

    MENU_COVER_FRAME = RES_DIR / "menu" / "coverFrame.png"
    MENU_CHECK_RANDOM = RES_DIR / "menu" / "checkRandom.mid"
    MENU_RANDOM_COVER = RES_DIR / "menu" / "randomSong.png"

    GAME_HEALTH = RES_DIR / "game" / "health.png"
    GAME_SONG_TIME = RES_DIR / "game" / "songTime.png"
    GAME_BREAK_BG = RES_DIR / "game" / "breakBg.png"

    PAUSE_TITLE = RES_DIR / "pause" / "pauseTitle.png"
    PAUSE_OPTION = RES_DIR / "pause" / "option.png"
    PAUSE_CHECK_ARROW = RES_DIR / "pause" / "checkArrow.png"

    SCORE_HEALTH = RES_DIR / "score" / "health.png"
    SCORE_COMPLETE = RES_DIR / "score" / "complete.mid"
    SCORE_FAIL = RES_DIR / "score" / "fail.mid"
    SCORE_STAT_DIR = RES_DIR / "score" / "stat"

    EXIT_TITLE = RES_DIR / "exit" / "exitTitle.png"
    EXIT_PRESS_KEY = RES_DIR / "exit" / "pressKey.png"

    DOOR_LEFT = RES_DIR / "gameReady" / "L.png"
    DOOR_RIGHT = RES_DIR / "gameReady" / "R.png"


class _Sim:
    """桌面模拟（main.py -simulate）参数。真机运行不使用这些值。"""

    # 显示：每个游戏像素放大成 SCALE×SCALE 的真实像素（128×64 -> 1024×512）
    SCALE = 8
    VSYNC = False                 # True 时尝试垂直同步（会抬高输入延迟，默认关）

    # 主循环最小间隔（ms）。越小输入延迟越低、CPU 越高；1~2 适合节奏游戏
    POLL_INTERVAL_MS = 2.0

    # 键位绑定：填 pygame 键名（"d" / "f" / "escape" / "space" / "left" ...）
    KEY_K1 = "d"
    KEY_K2 = "f"
    KEY_K3 = "j"
    KEY_K4 = "k"
    KEY_K5 = "escape"

    # 音频：8 声部方波合成
    AUDIO_ENABLED = True
    AUDIO_SAMPLE_RATE = 22050     # 采样率（越低延迟越小，但高频音会变差）
    AUDIO_BUFFER = 256            # mixer 缓冲帧数：256@22050 ≈ 11.6ms（越小延迟越低）
    AUDIO_CHANNELS = 8            # 同时发声的声部数（与 FPGA 的 8 路一致）
    AUDIO_VOLUME = 0.12           # 单声部幅度（8 声部叠加约 0.96，避免削波）
    AUDIO_NOTE_LEN_S = 0.5        # 每个音高预渲染的循环缓冲长度（秒）
    AUDIO_COMP_MS = -1            # 音频提前量补偿；-1 = 自动取一个 buffer 的时长


class Config:
    HARDWARE = _Hardware
    TIMING = _Timing
    JUDGE = _Judge
    MIDI = _Midi
    RENDER = _Render
    UI = _Ui
    FONTS = _Fonts
    PATHS = _Paths
    DOOR = _Door
    SIM = _Sim


CONFIG = Config()


# ---- 纯 tick/ms 换算（唯一权威实现，业务层不得另行编写换算公式） ----

def ms_to_tick(ms: float) -> int:
    """现实时间 ms -> Game tick（四舍五入到整数 tick）。"""
    return int(round(ms * CONFIG.TIMING.TICKS_PER_SEC / 1000.0))


def tick_to_ms(tick: int) -> float:
    """Game tick -> 现实时间 ms。"""
    return tick * 1000.0 / CONFIG.TIMING.TICKS_PER_SEC
