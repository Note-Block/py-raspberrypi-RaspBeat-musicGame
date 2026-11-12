"""Milestone 15 测试：成绩独立比较 + 原子 JSON + 截图。"""
import json

from content.models import GameResult, Grade, Status
from render.framebuffer import Framebuffer
from storage.atomic_json import atomic_read_json, atomic_write_json
from storage.grade_store import GradeStore
from storage.screenshot import framebuffer_to_image


def _result(song_id, score, grade, status, pure, far, lost, combo, when):
    return GameResult(song_id=song_id, score=score, grade=grade, status=status,
                      pure=pure, far=far, lost=lost, accuracy=0.0, max_combo=combo,
                      health_history=((0, 70),), completed_at=when)


def test_best_values_independent(tmp_path):
    gs = GradeStore(tmp_path / "grade.json")
    gs.load()
    gs.record(_result("s", 900, Grade.A, Status.F, 9, 1, 0, 10, "t1"))
    gs.record(_result("s", 800, Grade.B, Status.P, 10, 0, 0, 10, "t2"))
    gs.record(_result("s", 950, Grade.C, Status.C, 8, 1, 1, 9, "t3"))
    rec = gs.data["s"]
    # 三项最高值来自不同游玩
    assert rec["best_score"] == 950
    assert rec["best_status"] == "P"
    assert rec["best_grade"] == "A"
    gs.save()
    assert atomic_read_json(tmp_path / "grade.json")["s"]["best_score"] == 950


def test_atomic_write_read(tmp_path):
    p = tmp_path / "g.json"
    atomic_write_json(p, {"a": 1})
    assert atomic_read_json(p) == {"a": 1}


def test_screenshot_scale():
    fb = Framebuffer()
    fb.set_pixel(1, 1, 1)
    img = framebuffer_to_image(fb, scale=4)
    assert img.size == (512, 256)


def test_screenshot_orientation_matches_screen():
    """截图与屏幕同向（不再上下颠倒）：屏幕顶部点亮 -> 图片顶部行点亮。"""
    fb = Framebuffer()
    fb.set_pixel_fb(0, 0, 1)              # 屏幕最左上角（= 物理屏顶部）
    img = framebuffer_to_image(fb, scale=4)
    assert img.getpixel((0, 0)) == 1      # 图片第 0 行（顶部）
    assert img.getpixel((0, 255)) == 0    # 底部不被点亮
    fb2 = Framebuffer()
    fb2.set_pixel(1, 1, 1)                # 逻辑左下角 -> fb 行 63
    img2 = framebuffer_to_image(fb2, scale=4)
    assert img2.getpixel((0, 0)) == 0
    assert img2.getpixel((0, 255)) == 1   # 图片底部（屏幕底行）
