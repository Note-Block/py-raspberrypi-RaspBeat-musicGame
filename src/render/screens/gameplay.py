"""游戏画面：只读 GameSession snapshot，绘制 GUI / 轨道线 / 判定线 / Note。"""
from __future__ import annotations

from typing import Optional

from config import CONFIG, ms_to_tick
from content.models import JudgmentType, NoteType, VisualState
from render import perspective as P
from render.framebuffer import Framebuffer
from render.image import blit
from render.primitives import fill_polygon, fill_polygon_checker, fill_rect_checker, line, rect
from render.text_layout import draw_text, draw_text_top_right
from .base import ScreenBase
from .util import format_combo, format_mmss, format_score4

ADVANCE_TICK = ms_to_tick(CONFIG.TIMING.NOTE_ADVANCE_MS)


class GameplayScreen(ScreenBase):
    def __init__(self, ctx, app=None):
        super().__init__(ctx, app)
        self._now_ms = 0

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
        draw_text(fb, format_combo(snap.combo), self.ctx.font_3x4, *ui.GAME_COMBO_POS)

        # 歌曲时长（右上角参考系）
        elapsed = format_mmss(now)
        total = format_mmss(snap.song_total_tick)
        time_pos = self._top_right_ref(*ui.GAME_SONG_TIME_POS)
        draw_text_top_right(fb, f"{elapsed}/{total}", self.ctx.font_3x4, *time_pos)

        # 歌曲名称（右上角参考系）
        from render.marquee import Marquee
        title = Marquee(snap.song_title, ui.GAME_TITLE_MAX_CHARS).visible(self._now_ms)
        title_pos = self._top_right_ref(*ui.GAME_TITLE_POS)
        draw_text_top_right(fb, title, self.ctx.font_3x4, *title_pos)

        self._render_progress(fb, snap)

    # ---- 辅助 ----

    @staticmethod
    def _top_right_ref(rx: int, ry: int):
        from render.text_layout import top_right_ref
        return top_right_ref(rx, ry)

    def _render_health(self, fb: Framebuffer, health: int) -> None:
        ui = CONFIG.UI
        img = self.ctx.image(CONFIG.PATHS.GAME_HEALTH)
        if img:
            blit(fb, img, *ui.GAME_HEALTH_FRAME_POS, transparent=False)
        # 填充 (2,62)-(49,63)：宽 48，health 0~100
        fill_px = int(round(48 * health / 100.0))
        if fill_px > 0:
            fill_rect_checker(fb, 2, 62, 2 + fill_px - 1, 63)

    def _render_progress(self, fb: Framebuffer, snap) -> None:
        ui = CONFIG.UI
        img = self.ctx.image(CONFIG.PATHS.GAME_SONG_TIME)
        pos = self._top_right_ref(*ui.GAME_SONG_TIME_FRAME_TOP_RIGHT)
        if img:
            # 进度条框右上角对齐屏幕右上角
            blit(fb, img, pos[0] - img.width + 1, pos[1] - img.height + 1, transparent=False)
        if snap.song_total_tick > 0:
            ratio = max(0.0, min(1.0, snap.song_time_tick / snap.song_total_tick))
            # 填充条（实心）：从框左上角向右
            width = 124
            fill_px = int(round(width * ratio))
            if fill_px > 0:
                x0 = pos[0] - img.width + 2 if img else 2
                y_top = pos[1] - 1 if img else 63
                rect(fb, x0, y_top - 1, x0 + fill_px - 1, y_top - 1, 1)

    def _render_judgments(self, fb: Framebuffer, snap, now: int) -> None:
        ui = CONFIG.UI
        for j in snap.judgments:
            if j.lane in ui.JUDGMENT_POS:
                text = {
                    JudgmentType.PURE: "PURE",
                    JudgmentType.FAR: "FAR_",
                    JudgmentType.LOST: "LOST",
                }[j.result]
                draw_text(fb, text, self.ctx.font_3x4, *ui.JUDGMENT_POS[j.lane])

    def _render_notes(self, fb: Framebuffer, snap) -> None:
        now = snap.song_time_tick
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
            # 判定边（底边）完全离开屏幕下方则跳过
            if min(p[1] for p in quad) < 1:
                continue
            if note.visual_state is VisualState.LOST:
                fill_polygon_checker(fb, quad)
            else:
                fill_polygon(fb, quad, 1)
