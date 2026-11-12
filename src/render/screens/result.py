"""结束展示：歌曲信息 + Grade + Score + Status + Health 图 + 统计。"""
from __future__ import annotations

from typing import Optional

from config import CONFIG
from core.events import StateChange
from content.models import Grade, InputType, Key, State
from render.framebuffer import Framebuffer
from render.image import blit
from render.primitives import fill_rect_checker, line
from render.marquee import Marquee
from render.text_layout import draw_text, draw_text_rotated_cw_top_left
from .base import ScreenBase
from .util import format_score_result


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
        # 成绩/截图保存完成后等待 3s，且仅 K5 按键返回（K1~K4 无操作）
        if event.type is InputType.DOWN and event.key is Key.K5 and \
                self._now_ms - self._entered_ms >= CONFIG.TIMING.RESULT_RETURN_DELAY_MS:
            return StateChange(to_state=State.SONG_SELECT,
                               payload={"return_to": self.app.return_song_id()})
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

        # 血条框 + 曲线框二合一外框
        health = self.ctx.image(CONFIG.PATHS.SCORE_HEALTH)
        if health:
            blit(fb, health, *ui.RESULT_HEALTH_FRAME_POS)
        frame = self.ctx.image(CONFIG.PATHS.MENU_COVER_FRAME)
        if frame:
            blit(fb, frame, *ui.RESULT_COVER_FRAME_POS)
        cover = self._cover()
        if cover:
            blit(fb, cover, *ui.RESULT_COVER_POS)

        meta = self._meta()
        title = Marquee(meta.get("title", ""), ui.RESULT_TITLE_MAX_CHARS).visible(self._now_ms)
        draw_text(fb, title, self.ctx.font_3x4, *ui.RESULT_TITLE_POS)
        artist = Marquee(meta.get("artist", ""), 9).visible(self._now_ms)
        draw_text(fb, "Art:" + artist, self.ctx.font_3x4, *ui.RESULT_ARTIST_POS)
        draw_text(fb, "BPM:" + str(int(round(meta.get("bpm", 120))))[:5],
                  self.ctx.font_3x4, *ui.RESULT_BPM_POS)
        chart_author = Marquee(meta.get("chart_author", ""), 9).visible(self._now_ms)
        draw_text_rotated_cw_top_left(fb, "Map:" + chart_author,
                                      self.ctx.font_3x4, *ui.RESULT_CHART_AUTHOR_POS)

        # Grade / Score / Status
        # 等级按准确率：S 用 scoreBigFont/S.png，其余显示等级字符
        if result.grade is Grade.S:
            s_img = self.ctx.image(CONFIG.FONTS.FONT_SCORE_BIG_DIR / "S.png")
            if s_img:
                blit(fb, s_img, *ui.RESULT_GRADE_POS)
        else:
            draw_text(fb, result.grade.value, self.ctx.font_score_big, *ui.RESULT_GRADE_POS)
        draw_text(fb, format_score_result(result.score), self.ctx.font_score_num, *ui.RESULT_SCORE_POS)
        stat = self.ctx.image(CONFIG.PATHS.SCORE_STAT_DIR / f"{result.status.value}.png")
        if stat:
            blit(fb, stat, *ui.RESULT_STATUS_POS)

        self._render_health_bar(fb, result)
        self._render_accuracy_chart(fb, result)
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

    def _song_total_sec(self, result) -> int:
        """横轴总时长（秒）：完整歌曲长度；查不到目录时退回最后采样时间。"""
        if self.app is not None and self.app.catalog is not None:
            pkg = self.app.catalog.get(result.song_id)
            if pkg is not None and pkg.total_ms > 0:
                return max(1, int(round(pkg.total_ms / 1000.0)))
        return max(1, result.health_history[-1][0] if result.health_history else 1)

    def _render_health_bar(self, fb: Framebuffer, result) -> None:
        """结算血量条：48×3 棋盘填充，按最终血量比例。"""
        ui = CONFIG.UI
        final_health = result.health_history[-1][1] if result.health_history else 0
        final_health = max(0, min(100, final_health))
        x0, y0 = ui.RESULT_HEALTH_BAR_100_P1  # (78,53)
        x1, y1 = ui.RESULT_HEALTH_BAR_100_P2  # (125,55)
        width = x1 - x0 + 1  # 48
        fill_px = int(round(width * final_health / 100.0))
        if fill_px > 0:
            fill_rect_checker(fb, x0, y0, x0 + fill_px - 1, y1)

    def _render_accuracy_chart(self, fb: Framebuffer, result) -> None:
        """结算曲线：准确率随时间变化（0~100%）。

        横轴：完整歌曲时长；纵轴：准确率（底=0，顶=100）。
        初始 100 最高；完整结束终点延伸到图表右边；
        失败（L）：准确率在失败时刻瞬间归 0（竖直落底，不延伸到右边）。
        """
        ui = CONFIG.UI
        x0, y0 = ui.RESULT_HEALTH_CHART_P1
        x1, y1 = ui.RESULT_HEALTH_CHART_P2
        total_sec = self._song_total_sec(result)
        history = result.accuracy_history or ((0, 100),)
        pts = []
        for sec, acc in history:
            x = x0 + (x1 - x0) * sec / total_sec
            y = y0 + (y1 - y0) * acc / 100.0
            pts.append((int(round(x)), int(round(y))))
        if result.status.value == "L":
            # 失败：终点落底（准确率瞬间归 0）
            pts.append((pts[-1][0], y0))
        else:
            # 完整结束：终点到右边
            pts.append((x1, pts[-1][1]))
        for a, b in zip(pts, pts[1:]):
            line(fb, a[0], a[1], b[0], b[1], 1)

    def _render_stats(self, fb: Framebuffer, result) -> None:
        ui = CONFIG.UI
        acc_str = f"{result.accuracy:.1f}"
        acc_text = f"R:{'100' if acc_str == '100.0' else acc_str}%"  # 100.0% -> 100%
        col1 = [f"PURE:{result.pure}", f"FAR:{result.far}", f"LOST:{result.lost}"]
        col2 = [acc_text, f"C:{result.max_combo}"]
        self._draw_lines_top_left(fb, col1, ui.RESULT_STATS_COL1_TOP_LEFT)
        self._draw_lines_top_left(fb, col2, ui.RESULT_STATS_COL2_TOP_LEFT)

    def _draw_lines_top_left(self, fb: Framebuffer, lines, top_left) -> None:
        x, y = top_left
        h = self.ctx.font_3x4.height
        for i, text in enumerate(lines):
            bottom = y - (i + 1) * h - i * 1 + 1
            draw_text(fb, text, self.ctx.font_3x4, x, bottom)
