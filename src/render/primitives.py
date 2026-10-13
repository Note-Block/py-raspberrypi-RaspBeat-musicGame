"""基础绘图原语。所有坐标均为 1-based 左下角逻辑坐标。"""
from __future__ import annotations

from typing import List, Sequence, Tuple

from .framebuffer import Framebuffer, H, W

Point = Tuple[int, int]


def pixel(fb: Framebuffer, x: int, y: int, value: int = 1) -> None:
    fb.set_pixel(x, y, value)


def line(fb: Framebuffer, x0: int, y0: int, x1: int, y1: int, value: int = 1) -> None:
    """Bresenham 直线。"""
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    x, y = x0, y0
    while True:
        fb.set_pixel(x, y, value)
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x += sx
        if e2 <= dx:
            err += dx
            y += sy


def rect(fb: Framebuffer, x1: int, y1: int, x2: int, y2: int, value: int = 1) -> None:
    """填充矩形（两个端点均包含）。"""
    xa, xb = sorted((x1, x2))
    ya, yb = sorted((y1, y2))
    for y in range(ya, yb + 1):
        for x in range(xa, xb + 1):
            fb.set_pixel(x, y, value)


def rect_frame(fb: Framebuffer, x1: int, y1: int, x2: int, y2: int, value: int = 1) -> None:
    """矩形边框。"""
    xa, xb = sorted((x1, x2))
    ya, yb = sorted((y1, y2))
    for x in range(xa, xb + 1):
        fb.set_pixel(x, ya, value)
        fb.set_pixel(x, yb, value)
    for y in range(ya, yb + 1):
        fb.set_pixel(xa, y, value)
        fb.set_pixel(xb, y, value)


def fill_rect_checker(fb: Framebuffer, x1: int, y1: int, x2: int, y2: int) -> None:
    """棋盘填充：逻辑像素 x+y 为偶数 -> 白，奇数 -> 黑。"""
    xa, xb = sorted((x1, x2))
    ya, yb = sorted((y1, y2))
    for y in range(ya, yb + 1):
        for x in range(xa, xb + 1):
            fb.set_pixel(x, y, 1 if ((x + y) & 1) == 0 else 0)


def fill_polygon(fb: Framebuffer, points: Sequence[Point], value: int = 1) -> None:
    """扫描线填充（凸/凹均可，奇偶规则）。points 为逻辑坐标。"""
    if len(points) < 3:
        return
    ys = [p[1] for p in points]
    y_min, y_max = min(ys), max(ys)
    for y in range(int(round(y_min)), int(round(y_max)) + 1):
        xs: List[float] = []
        n = len(points)
        for i in range(n):
            x0, y0 = points[i]
            x1, y1 = points[(i + 1) % n]
            if (y0 <= y < y1) or (y1 <= y < y0):
                xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            xa = int(round(xs[k]))
            xb = int(round(xs[k + 1]))
            for x in range(min(xa, xb), max(xa, xb) + 1):
                fb.set_pixel(x, y, value)


def quad(fb: Framebuffer, p1: Point, p2: Point, p3: Point, p4: Point, value: int = 1) -> None:
    fill_polygon(fb, [p1, p2, p3, p4], value)


def fill_polygon_checker(fb: Framebuffer, points: Sequence[Point]) -> None:
    """棋盘填充多边形：逻辑像素 x+y 为偶数 -> 白。"""
    if len(points) < 3:
        return
    ys = [p[1] for p in points]
    y_min, y_max = min(ys), max(ys)
    n = len(points)
    for y in range(int(round(y_min)), int(round(y_max)) + 1):
        xs: List[float] = []
        for i in range(n):
            x0, y0 = points[i]
            x1, y1 = points[(i + 1) % n]
            if (y0 <= y < y1) or (y1 <= y < y0):
                xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            xa = int(round(xs[k]))
            xb = int(round(xs[k + 1]))
            for x in range(min(xa, xb), max(xa, xb) + 1):
                fb.set_pixel(x, y, 1 if ((x + y) & 1) == 0 else 0)
