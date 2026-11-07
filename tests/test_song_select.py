"""歌曲菜单列表动画与文本位置回归。

需求：
- 歌曲名/得分/状态 相对栏左下角统一向左下移动 1px（x-1, y-1）。
- 列表滚动动画 QUINTIC_OUT、时长 SELECT_LIST_SCROLL_MS(300ms)。
- 选中行左滑动画：与列表滚动同时长、同缓动。
"""
from config import CONFIG
from content.models import InputEvent, InputType, Key
from render.framebuffer import Framebuffer
from render.screens.base import RenderContext
from render.screens.song_select import SongSelectScreen, _quintic_out


class _FakeCatalog:
    def __init__(self, song_ids):
        self.song_ids = list(song_ids)

    def get(self, song_id):
        return None

    def pick_random(self, rng=None):
        return None


class _FakeGradeStore:
    def get_best(self, song_id):
        return None


class _FakeApp:
    def __init__(self, song_ids=("A", "B", "C")):
        self.catalog = _FakeCatalog(song_ids)
        self.grade_store = _FakeGradeStore()

    def start_preview(self, song_id):
        pass

    def stop_preview(self):
        pass


def _down(key: Key) -> InputEvent:
    return InputEvent(key=key, type=InputType.DOWN, game_tick=0, sequence=0)


def _up(key: Key) -> InputEvent:
    return InputEvent(key=key, type=InputType.UP, game_tick=0, sequence=0)


def _screen(song_ids=("A", "B", "C")) -> SongSelectScreen:
    s = SongSelectScreen(None, _FakeApp(song_ids))
    s.enter()
    return s


# ---- 缓动 ----

def test_quintic_out_shape():
    assert _quintic_out(0.0) == 0.0
    assert _quintic_out(1.0) == 1.0
    assert _quintic_out(0.5) > 0.5          # 前段快、后段减速


# ---- 列表滚动 ----

def test_scroll_tween_quintic_out_500ms():
    s = _screen()
    s.update(0)
    s.handle_event(_down(Key.K4))           # index 0 -> 1
    s.update(100)
    assert s._visual_target == 1
    assert s._visual == 0.0                 # tween 刚起步，还在原位置
    s.update(200)                           # u = 100/500
    assert abs(s._visual - _quintic_out(100 / 500)) < 1e-9
    s.update(600)                           # u >= 1
    assert s._visual == 1.0
    assert s._visual_target is None


def test_press_ignored_during_scroll_animation():
    """滚动动画播放期间，K1/K4 无效（动画播放优先）。"""
    s = _screen()
    s.update(0)
    s.update(500)
    s.handle_event(_down(Key.K4))           # -> 1，动画即将开始
    s.update(510)                           # tween 起步
    s.handle_event(_down(Key.K4))           # 动画中按下：无效
    s.update(760)                           # 动画进行中
    assert s.index == 1
    s.handle_event(_up(Key.K4))             # 松手
    s.update(1010)                          # 动画结束：未按住，不继续
    assert s.index == 1
    assert s._visual == 1.0


def test_hold_scrolls_continuously_until_release():
    """按住 K4/K1：每次动画结束瞬间继续滚动，直到边界；松手即停。"""
    s = _screen()                           # RANDOM, A, B, C
    s.update(0)
    s.update(500)
    s.handle_event(_down(Key.K4))           # 按住不放
    assert s.index == 1
    s.update(510)
    assert s.index == 1
    s.update(1010)                          # 动画完成：仍按住 -> 继续
    assert s.index == 2
    s.update(1510)
    s.update(2010)                          # 完成 -> 继续
    assert s.index == 3
    s.update(2510)
    s.update(3010)                          # 完成：已到边界，停住（不循环）
    assert s.index == 3
    s.handle_event(_up(Key.K4))             # 松手
    s.update(3510)
    assert s.index == 3

    s.handle_event(_down(Key.K1))           # 反向连续
    assert s.index == 2
    s.update(3520)
    s.update(4020)                          # 完成 -> 继续
    assert s.index == 1
    s.update(4520)
    s.update(5020)                          # 完成 -> 继续
    assert s.index == 0
    s.update(5520)
    s.update(6020)                          # 完成：顶部边界，停住
    assert s.index == 0


def test_no_wrap_at_boundaries():
    """列表禁止越界且不循环滚动。"""
    s = _screen()
    s.update(0)
    s.update(500)
    s.handle_event(_down(Key.K1))           # 顶部再往上：不动
    s.handle_event(_up(Key.K1))
    s.update(510)
    s.update(1010)
    assert s.index == 0

    t = 1010
    for _ in range(3):                      # 单按三次：每次只走 1 行
        s.handle_event(_down(Key.K4))
        t += 10
        s.update(t)                         # tween 起步
        t += 400
        s.update(t)                         # 动画中
        s.handle_event(_up(Key.K4))         # 完成前松手
        t += 110
        s.update(t)                         # 完成：未按住，不继续
    assert s.index == 3

    s.handle_event(_down(Key.K4))           # 底部再往下：不动
    t += 10
    s.update(t)
    t += 600
    s.update(t)
    assert s.index == 3


# ---- 选中行左滑 ----

def test_selected_row_slides_left_with_same_tween():
    s = _screen()
    s.update(0)                             # 进入菜单：选中行开始左滑
    assert s._sel_value(0) == 0.0
    s.update(250)                           # u=0.5
    assert abs(s._sel_value(0) - _quintic_out(0.5)) < 1e-9
    s.update(500)
    assert s._sel_value(0) == 1.0

    s.handle_event(_down(Key.K4))           # 选中行 0 -> 1
    s.handle_event(_up(Key.K4))
    s.update(510)
    assert s._sel_value(1) == 0.0           # 新选中行从 0 开始
    assert s._sel_value(0) == 1.0           # 旧选中行开始滑回（目标 0）
    s.update(510 + 250)
    assert abs(s._sel_value(0) - (1.0 - _quintic_out(0.5))) < 1e-9
    assert abs(s._sel_value(1) - _quintic_out(0.5)) < 1e-9
    s.update(510 + 500)
    assert s._sel_value(0) == 0.0
    assert s._sel_value(1) == 1.0


def test_unselected_rows_never_slide():
    s = _screen()
    s.update(0)
    s.update(500)
    s.handle_event(_down(Key.K4))
    s.update(510 + 500)
    assert s._sel_value(2) == 0.0


def test_slide_back_animation_applied_in_render():
    """被取消选中的行：左边缘像素随 tween 从 60 滑回 65（渲染层必须对
    非选中行也应用滑回值——旧实现只对选中行应用，导致滑回瞬间归位）。"""
    s = _screen()
    s.ctx = RenderContext()
    fb = Framebuffer()
    s.update(0)
    s.update(500)                       # 初始选中行(RANDOM)滑到位
    s.handle_event(_down(Key.K4))       # 选中 0 -> 1
    s.handle_event(_up(Key.K4))
    s.update(510)                       # tween 从这一帧开始
    s.update(1010)                      # 500ms 后：滚动 + 滑出/滑回全部结束
    s.render(fb)
    # 静态下：旧行(index0)在 s=3 栏（y=33..41），左边缘回到 x=65
    # （y=40 是栏内空白行，避开 3x4 文字）
    assert fb.get_pixel(65, 40) == 1
    assert fb.get_pixel(60, 40) == 0
    # 新选中行(index1)在 s=4 栏（y=25..33），左边缘滑到 x=60
    assert fb.get_pixel(60, 29) == 1

    # 动画中间态：让「未选中」的行 0 处于半滑回状态（等价于切走选中后的中间帧），
    # 行静止在 s=3 栏，左边缘应在 60..65 之间而不是一步回到 65
    s._begin_sel_tween(0, 1.0)
    s.update(1011)
    s.update(1011 + 65)                 # u=0.13，QUINTIC_OUT 已走约一半
    s.render(fb)
    assert fb.get_pixel(65, 40) == 0    # 还没回到 65
    assert fb.get_pixel(60, 40) == 0    # 也没在滑出终点
    assert any(fb.get_pixel(x, 40) for x in range(61, 65))   # 边缘在中间位置



# ---- 歌曲名滚动：只有选中行 ----

def test_only_selected_row_scrolls_name():
    """只有选中的行才滚动超长歌名；其余行任何时刻都是直接截断。"""
    s = _screen()
    s.update(0)
    s.update(500)
    s.handle_event(_down(Key.K4))       # 选中 "A"（index 1）
    s.handle_event(_up(Key.K4))
    s.update(510)
    s.update(1010)
    assert s.index == 1

    name = "VeryLongSongTitle"
    slot = CONFIG.UI.SELECT_ITEM_NAME_MAX_CHARS
    # 选中行：静止 1s 后每 500ms 左移 1 字符
    assert s._row_name(name, 1, 1500) == name[2:2 + slot].ljust(slot)
    assert s._row_name(name, 1, 1500) != name[:slot]
    # 未选中行：任意时刻都直接截断，不滚动
    assert s._row_name(name, 0, 1500) == name[:slot]
    assert s._row_name(name, 0, 999999) == name[:slot]


# ---- 文本位置（需求：x-1, y-1） ----

def test_item_text_positions_moved_left_down_one():
    ui = CONFIG.UI
    assert ui.SELECT_ITEM_NAME_POS == (2, 3)
    assert ui.SELECT_ITEM_SCORE_POS == (34, 2)
    assert ui.SELECT_ITEM_STATUS_POS == (51, 2)
    assert ui.SELECT_ITEM_GRADE_POS == (57, 2)      # 等级一并左移（用户手动调整）
    assert ui.SELECT_LIST_SCROLL_MS == 500
