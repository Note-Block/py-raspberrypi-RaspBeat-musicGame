"""结束展示：歌曲信息 + Grade + Score + Status + Health 图 + 统计。"""
from __future__ import annotations

from typing import Optional

from config import CONFIG
from core.events import StateChange
from content.models import InputType, State
from render.framebuffer import Framebuffer
from render.image import blit
from render.primitives import line
from render.text_layout import draw_text, draw_text_rotated_cw
from .base import ScreenBase
from .util import format_score4


class ResultScreen(ScreenBase):
    def __init__(self, ctx, app=None):
        super().__init__(ctx, app)
        self._entered_ms: Optional[int] = None
        self._now_ms = 0

    def enter(self, *args, **kwargs) -> None:
        self._entered_ms = None

    def handle_event(self, event) -> Optional[StateChange]:
        if self._entered_ms is None:
            return None
        # 成绩/截图保存完成后等待 1s，再按任意键返回
        if self._now_ms - self._entered_ms < CONFIG.TIMING.RESULT_RETURN_DELAY_MS:
            return None
        if event.type is InputType.DOWN:
            return StateChange(to_state=State.SONG_SELECT, payload={"return_to": self.app.return_song_id()})
        return None

    def update(self, now_ms: int):
        self._now_ms = now_ms
        if self._entered_ms is None:
            self._entered_ms = now_ms
        return None

    def render(self, fb: Framebuffer) -> None:
        fb.clear()
        result = self.app.current_result if self.app else None
        if result is None:
            return
        ui = CONFIG.UI

        # 固定健康框 + 封面框 + 封面
        health = self.ctx.image(CONFIG.PATHS.SCORE_HEALTH)
        if health:
            blit(fb, health, *ui.RESULT_HEALTH_FRAME_POS, transparent=False)
        frame = self.ctx.image(CONFIG.PATHS.MENU_COVER_FRAME)
        if frame:
            blit(fb, frame, *ui.RESULT_COVER_FRAME_POS, transparent=False)
        cover = self._cover()
        if cover:
            blit(fb, cover, *ui.RESULT_COVER_POS, transparent=False)

        meta = self._meta()
        draw_text(fb, meta.get("title", "")[:ui.RESULT_TITLE_MAX_CHARS],
                  self.ctx.font_3x4, *ui.RESULT_TITLE_POS)
        draw_text(fb, "Art:" + meta.get("artist", "")[:9], self.ctx.font_3x4, *ui.RESULT_ARTIST_POS)
        draw_text(fb, "BPM:" + str(int(round(meta.get("bpm", 120))))[:5],
                  self.ctx.font_3x4, *ui.RESULT_BPM_POS)
        draw_text_rotated_cw(fb, "Map:" + meta.get("chart_author", "")[:9],
                             self.ctx.font_3x4, *ui.RESULT_CHART_AUTHOR_POS)

        # Grade / Score / Status
        draw_text(fb, result.grade.value, self.ctx.font_score_big, *ui.RESULT_GRADE_POS)
        draw_text(fb, format_score4(result.score), self.ctx.font_score_num, *ui.RESULT_SCORE_POS)
        stat = self.ctx.image(CONFIG.PATHS.SCORE_STAT_DIR / f"{result.status.value}.png")
        if stat:
            blit(fb, stat, *ui.RESULT_STATUS_POS, transparent=True)

        self._render_health_chart(fb, result)
        self._render_stats(fb, result)

    # ---- 辅助 ----

    def _cover(self):
        if self.app is None:
            return None
        song_id = self.app.current_song_id()
        pkg = self.app.catalog.get(song_id) if self.app.catalog else None
        return self.ctx.image(pkg.meta.cover_path) if pkg else None

    def _meta(self) -> dict:
        if self.app is None:
            return {"title": "", "artist": "", "chart_author": "", "bpm": 120}
        song_id = self.app.current_song_id()
        pkg = self.app.catalog.get(song_id) if self.app.catalog else None
        if pkg is None:
            return {"title": song_id, "artist": "", "chart_author": "", "bpm": 120}
        return {"title": pkg.meta.title, "artist": pkg.meta.artist,
                "chart_author": pkg.meta.chart_author, "bpm": pkg.bpm}

    def _render_health_chart(self, fb: Framebuffer, result) -> None:
        ui = CONFIG.UI
        x0, y0 = ui.RESULT_HEALTH_CHART_P1
        x1, y1 = ui.RESULT_HEALTH_CHART_P2
        # 横轴：时间（秒），纵轴：Health
        total_sec = max(1, result.health_history[-1][0] if result.health_history else 1)
        pts = []
        for sec, hp in result.health_history:
            x = x0 + (x1 - x0) * sec / total_sec
            y = y0 + (y1 - y0) * hp / 100.0
            pts.append((int(round(x)), int(round(y))))
        # 失败：终点到底边；成功：终点到右边
        if result.status.value == "L":
            pts.append((pts[-1][0], y0))
        else:
            pts.append((x1, pts[-1][1]))
        for a, b in zip(pts, pts[1:]):
            line(fb, a[0], a[1], b[0], b[1], 1)

    def _render_stats(self, fb: Framebuffer, result) -> None:
        ui = CONFIG.UI
        col1 = [f"PURE:{result.pure}", f"FAR:{result.far}", f"LOST:{result.lost}"]
        col2 = [f"R:{result.accuracy:.1f}%", f"C:{result.max_combo}"]
        self._draw_lines_top_left(fb, col1, ui.RESULT_STATS_COL1_TOP_LEFT)
        self._draw_lines_top_left(fb, col2, ui.RESULT_STATS_COL2_TOP_LEFT)

    def _draw_lines_top_left(self, fb: Framebuffer, lines, top_left) -> None:
        x, y = top_left
        h = self.ctx.font_3x4.height
        for i, text in enumerate(lines):
            bottom = y - (i + 1) * h - i * 1 + 1
            draw_text(fb, text, self.ctx.font_3x4, x, bottom)
