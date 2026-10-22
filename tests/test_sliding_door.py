"""滑动门过场：位置、缓动方向、动画完成状态。"""
from config import CONFIG
from render.framebuffer import Framebuffer
from render.image import Bitmap, WHITE
from render.sliding_door import SlidingDoor


class _FakeCtx:
    """提供两张全白门图（L 85x64 / R 65x64），与真实资源同尺寸。"""

    def image(self, path):
        name = str(path).split("/")[-1].split("\\")[-1]
        w = 85 if name == "L.png" else 65
        bmp = Bitmap(w, 64)
        for y in range(64):
            for x in range(w):
                bmp.set(x, y, WHITE)
        return bmp


def _door():
    return SlidingDoor(_FakeCtx())


def test_closed_covers_screen_corners():
    fb = Framebuffer()
    d = _door()
    d.close_now()
    assert d.is_closed and not d.is_open
    d.render(fb)
    # L 左下角在屏幕左下角；R 右上角在屏幕右上角
    assert fb.get_pixel(1, 1) == 1
    assert fb.get_pixel(128, 64) == 1
    # 门满高覆盖：L 左上角 / R 右下角
    assert fb.get_pixel(1, 64) == 1
    assert fb.get_pixel(128, 1) == 1
    # 中缝重叠区域也被覆盖
    assert fb.get_pixel(64, 32) == 1
    assert fb.get_pixel(85, 32) == 1


def test_open_renders_nothing():
    fb = Framebuffer()
    d = _door()
    assert d.is_open
    d.render(fb)
    assert fb.get_pixel(1, 1) == 0
    assert fb.get_pixel(128, 64) == 0
    assert fb.get_pixel(64, 32) == 0


def test_open_moves_slow_then_fast():
    """开门 QUINTIC_IN（慢变快）：u=0.25 时几乎没动，u=0.75 时已开出缝隙。"""
    dur = CONFIG.DOOR.DURATION_MS
    d = _door()
    d.close_now()
    d.start_open(1000)
    d.update(1000 + dur // 4)  # u = 0.25 -> progress = 1 - 0.25^5 ≈ 0.999（几乎没动）
    assert d._progress > 0.99
    fb = Framebuffer()
    d.render(fb)
    assert fb.get_pixel(66, 32) == 1   # 中缝仍被覆盖（慢启动）

    d.update(1000 + 3 * dur // 4)  # u = 0.75 -> progress = 1 - 0.75^5 ≈ 0.763
    assert 0.75 < d._progress < 0.78
    fb = Framebuffer()
    d.render(fb)
    # L 左移 20px（覆盖 1..65），R 右移 15px（覆盖 79..128），中缝 66..78 打开
    assert fb.get_pixel(65, 32) == 1
    assert fb.get_pixel(66, 32) == 0
    assert fb.get_pixel(78, 32) == 0
    assert fb.get_pixel(79, 32) == 1


def test_close_moves_fast_then_slow():
    """关门 QUINTIC_OUT（快变慢）：u=0.25 时已基本合上，u=0.75 时完全合上。"""
    dur = CONFIG.DOOR.DURATION_MS
    d = _door()
    d.start_close(1000)
    d.update(1000 + dur // 4)  # u = 0.25 -> progress = 1 - 0.75^5 ≈ 0.763（快速合上）
    assert 0.75 < d._progress < 0.78
    fb = Framebuffer()
    d.render(fb)
    assert fb.get_pixel(66, 32) == 0   # 中缝只剩 66..78 未覆盖

    d.update(1000 + 3 * dur // 4)  # u = 0.75 -> progress ≈ 0.999（几乎全关）
    assert d._progress > 0.99
    fb = Framebuffer()
    d.render(fb)
    assert fb.get_pixel(66, 32) == 1


def test_animations_complete():
    d = _door()
    d.start_close(0)
    d.update(CONFIG.DOOR.DURATION_MS)
    assert d.is_closed and not d.animating
    d.start_open(0)
    d.update(CONFIG.DOOR.DURATION_MS)
    assert d.is_open and not d.animating


def test_close_now_no_animation():
    d = _door()
    d.close_now()
    d.update(9999)
    assert d.is_closed and not d.animating
