"""游戏画面：只读 GameSession snapshot，绘制 GUI / 轨道线 / 判定线 / Note。"""
from __future__ import annotations

from typing import Optional

from config import CONFIG, ms_to_tick
from content.models import JudgmentType, LifeState, NoteType, VisualState
from render import perspective as P
from render.break_overlay import BreakOverlay
from render.framebuffer import Framebuffer
from render.image import blit
from render.primitives import fill_polygon, fill_polygon_checker, fill_rect_checker, line, rect
from render.text_layout import draw_text, draw_text_top_right, measure_text
from .base import ScreenBase
from .util import format_combo, format_mmss, format_score4

ADVANCE_TICK = ms_to_tick(CONFIG.TIMING.NOTE_ADVANCE_MS)


def _clip_polygon_above(points, y_cut: float):
    """Sutherland-Hodgman：裁剪多边形，保留 y >= y_cut 部分（判定线上方）。"""
    out = []
    n = len(points)
    for i in range(n):
        p = points[i]
        q = points[(i + 1) % n]
        p_in = p[1] >= y_cut
        q_in = q[1] >= y_cut
        if p_in:
            out.append((p[0], p[1]))
        if p_in != q_in and q[1] != p[1]:
            t = (y_cut - p[1]) / (q[1] - p[1])
            out.append((p[0] + t * (q[0] - p[0]), y_cut))
    return out


class GameplayScreen(ScreenBase):
    def __init__(self, ctx, app=None):
        super().__init__(ctx, app)
        self._now_ms = 0
        self._break_overlay = BreakOverlay(ctx)

    def update(self, now_ms: int):
        self._now_ms = now_ms
        return None

    def render(self, fb: Framebuffer) -> None:
        fb.clear()
        snap = self.app.current_snapshot() if self.app else None
        if snap is None:
            return
        ui = CONFIG.UI
        now = snap.song_time_tick

        # 1) 谱面 Note（在 GUI 与轨道线之前）
        self._render_notes(fb, snap)

        # 2) 轨道边线（Note 之后重绘）
        P.draw_lane_lines(fb)

        # 3) 判定线
        line(fb, CONFIG.RENDER.JUDGE_LINE_X1, CONFIG.RENDER.JUDGE_LINE_Y,
             CONFIG.RENDER.JUDGE_LINE_X2, CONFIG.RENDER.JUDGE_LINE_Y, 1)

        # 4) GUI
        self._render_health(fb, snap.health)
        self._render_judgments(fb, snap, now)

        draw_text(fb, snap.grade.value, self.ctx.font_big, *ui.GAME_GRADE_POS)
        draw_text(fb, format_score4(snap.score), self.ctx.font_3x4, *ui.GAME_SCORE_POS)
        draw_text(fb, f"{snap.accuracy}%", self.ctx.font_3x4, *ui.GAME_ACCURACY_POS)
        draw_text(fb, format_combo(snap.combo), self.ctx.font_3x4, *ui.GAME_COMBO_POS)

        # 歌曲时长（右上角参考系）。前奏为负时间：主串位置完全不变，
        # 仅在左侧 1px 间隙外加一个 "-"（与时间同字体，遵守字符串排布）。
        elapsed_tick = snap.song_elapsed_tick
        total = format_mmss(snap.song_total_tick)
        if elapsed_tick < 0:
            time_text = f"{format_mmss(-elapsed_tick)}/{total}"
        else:
            time_text = f"{format_mmss(min(elapsed_tick, snap.song_total_tick))}/{total}"
        time_pos = self._top_right_ref(*ui.GAME_SONG_TIME_POS)
        draw_text_top_right(fb, time_text, self.ctx.font_3x4, *time_pos)
        if elapsed_tick < 0:
            # "-" 右边缘与时间串左边缘之间留 1px 空隙
            w = measure_text(time_text, self.ctx.font_3x4)
            draw_text_top_right(fb, "-", self.ctx.font_3x4, time_pos[0] - w - 1, time_pos[1])

        # 歌曲名称（右上角参考系）
        from render.marquee import Marquee
        title = Marquee(snap.song_title, ui.GAME_TITLE_MAX_CHARS).visible(self._now_ms)
        title_pos = self._top_right_ref(*ui.GAME_TITLE_POS)
        draw_text_top_right(fb, title, self.ctx.font_3x4, *title_pos)

        self._render_progress(fb, snap)
        self._render_break_overlay(fb, snap)

    # ---- 辅助 ----

    @staticmethod
    def _top_right_ref(rx: int, ry: int):
        from render.text_layout import top_right_ref
        return top_right_ref(rx, ry)

    def _render_health(self, fb: Framebuffer, health: int) -> None:
        ui = CONFIG.UI
        img = self.ctx.image(CONFIG.PATHS.GAME_HEALTH)
        if img:
            blit(fb, img, *ui.GAME_HEALTH_FRAME_POS)
        # 填充 (2,62)-(49,63)：宽 48，health 0~100
        fill_px = int(round(48 * health / 100.0))
        if fill_px > 0:
            fill_rect_checker(fb, 2, 62, 2 + fill_px - 1, 63)

    def _render_progress(self, fb: Framebuffer, snap) -> None:
        ui = CONFIG.UI
        img = self.ctx.image(CONFIG.PATHS.GAME_SONG_TIME)
        if img:
            # 进度条外框，左下角 (74,61)
            blit(fb, img, *ui.GAME_SONG_TIME_FRAME_POS)
        if snap.song_total_tick > 0:
            ratio = max(0.0, min(1.0, snap.song_elapsed_tick / snap.song_total_tick))
            x0, y0 = ui.GAME_SONG_TIME_FILL_100_P1  # (80,62)
            x1, y1 = ui.GAME_SONG_TIME_FILL_100_P2  # (127,63)
            width = x1 - x0 + 1  # 48
            fill_px = int(round(width * ratio))
            if fill_px > 0:
                # 实心填充，画在外框之上；0% 时厚度为 0
                rect(fb, x0, y0, x0 + fill_px - 1, y1, 1)

    def _render_break_overlay(self, fb: Framebuffer, snap) -> None:
        """休息倒计时遮盖（前奏/中场休息）。"""
        if snap.overlay is not None:
            self._break_overlay.render(fb, snap.overlay)

    def _render_judgments(self, fb: Framebuffer, snap, now: int) -> None:
        ui = CONFIG.UI
        for j in snap.judgments:
            if j.lane in ui.JUDGMENT_POS:
                text = {
                    JudgmentType.PURE: "PURE",
                    JudgmentType.FAR: "FAR",
                    JudgmentType.LOST: "LOST",
                }[j.result]
                draw_text(fb, text, self.ctx.font_3x4, *ui.JUDGMENT_POS[j.lane])

    def _render_notes(self, fb: Framebuffer, snap) -> None:
        now = snap.song_time_tick
        judge_y = CONFIG.RENDER.JUDGE_LINE_Y
        for note in snap.notes:
            if note.visual_state is VisualState.HIT_REMOVE:
                continue
            if now < note.head_time - ADVANCE_TICK:
                continue
            if note.note_type is NoteType.SINGLE:
                quad = P.project_single(note.lane, note.head_time, now)
            else:
                tail = note.tail_time or note.head_time
                quad = P.project_long(note.lane, note.head_time, tail, now)
            if not quad:
                continue
            # 完全离开屏幕（下方或上方）才跳过
            if max(p[1] for p in quad) < 1 or min(p[1] for p in quad) > 64:
                continue
            if note.visual_state is VisualState.LOST:
                # 未击中：棋盘填充（长键/短键相同）
                fill_polygon_checker(fb, quad)
            elif note.note_type is NoteType.LONG and note.life_state is LifeState.HOLDING:
                # 长键击中按住中：y < 判定线的部分消失，上方正常显示
                clipped = _clip_polygon_above(quad, judge_y)
                if clipped:
                    fill_polygon(fb, clipped, 1)
            else:
                fill_polygon(fb, quad, 1)
