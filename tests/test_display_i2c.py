"""I2C 显示：脏页刷新与总线错误容错（不依赖真实 smbus2）。"""
from config import CONFIG
from hardware.display_i2c import I2cDisplay
from render.framebuffer import Framebuffer


def _display():
    d = I2cDisplay()
    d._bus = object()          # 占位，避免 init() 打开真实总线
    return d


def test_first_write_is_full_refresh_then_only_dirty_pages():
    d = _display()
    written = []
    d.write_pages = lambda fb, pages, data=None: written.append(list(pages))

    fb = Framebuffer()
    d.write(fb)
    assert written[-1] == list(range(8))      # 首帧全刷

    d.write(fb)
    assert len(written) == 1                  # 内容未变：不写

    fb.set_pixel(1, 1, 1)                     # 只改左下角 -> 第 7 页
    d.write(fb)
    assert written[-1] == [7]


def test_bus_error_is_retried_and_never_raises():
    d = _display()
    calls = []

    def boom(fb, pages, data=None):
        calls.append(list(pages))
        if len(calls) == 1:
            raise OSError(121, "Remote I/O error")

    d.write_pages = boom
    fb = Framebuffer()
    d.write(fb)                                # 第一次失败 -> 重试成功
    assert len(calls) == 2
    assert d._last_frame is not None


def test_bus_error_twice_recovers_and_forces_full_refresh():
    d = _display()

    def always_fail(fb, pages, data=None):
        raise OSError(121, "Remote I/O error")

    d.write_pages = always_fail
    fb = Framebuffer()
    d.write(fb)                                # 不得抛异常
    assert d._bus is None                      # 已重置总线
    assert d._last_frame is None               # 下帧强制全刷

    written = []
    d._bus = object()
    d.write_pages = lambda fb, pages, data=None: written.append(list(pages))
    d.write(fb)
    assert written[-1] == list(range(8))
