"""歌曲选择界面：左侧歌曲信息 + 右侧 8 项滚动列表 + RANDOM + 预览。"""
from __future__ import annotations

import random
from typing import List, Optional

from config import CONFIG
from core.events import StateChange
from content.models import InputType, Key, State
from render.framebuffer import Framebuffer
from render.image import blit
from render.marquee import Marquee
from render.primitives import rect_frame
from render.text_layout import draw_text, draw_text_rotated_cw_top_left, draw_text_top_right
from .base import ScreenBase
from .util import format_score4


class SongSelectScreen(ScreenBase):
    def __init__(self, ctx, app=None):
        super().__init__(ctx, app)
        self.index = 0
        self._visual = 0.0        # 列表滚动动画的连续位置（单位=栏）
        self._last_ms: Optional[int] = None
        self._now_ms = 0
        self._k5_down_ms: Optional[int] = None
        self._return_to: Optional[str] = None

    # ---- 列表 ----

    @property
    def entries(self) -> List[str]:
        if self.app is None or self.app.catalog is None:
            return ["RANDOM"]
        return ["RANDOM"] + list(self.app.catalog.song_ids)

    def enter(self, *args, **kwargs) -> None:
        self.index = 0
        self._k5_down_ms = None
        self._last_ms = None
        # 返回时默认选中：RANDOM 关卡返回选 RANDOM；实际歌曲返回选该歌曲
        ret = kwargs.get("return_to") if isinstance(kwargs, dict) else None
        if ret:
            try:
                self.index = self.entries.index(ret)
            except ValueError:
                self.index = 0
        self._visual = float(self.index)
        self._start_preview()

    def exit(self) -> None:
        if self.app is not None:
            self.app.stop_preview()

    def _start_preview(self) -> None:
        if self.app is None:
            return
        song_id = self.entries[self.index] if 0 <= self.index < len(self.entries) else "RANDOM"
        self.app.start_preview(song_id)

    # ---- 输入 ----

    def handle_event(self, event) -> Optional[StateChange]:
        if event.type is InputType.DOWN:
            if event.key is Key.K1:
                self.index = max(0, self.index - 1)          # 往上
                self._start_preview()
            elif event.key is Key.K4:
                self.index = min(len(self.entries) - 1, self.index + 1)   # 往下
                self._start_preview()
            elif event.key is Key.K5:
                self._k5_down_ms = self._now_ms
            elif event.key in (Key.K2, Key.K3):
                entry = self.entries[self.index]
                song_id = entry
                if entry == "RANDOM":
                    pkg = self.app.catalog.pick_random(rng=random.Random())
                    song_id = pkg.song_id if pkg else None
                if song_id is None:
                    return None
                # return_to 记录「菜单里选中的是哪一项」，用于从关卡返回时恢复选中
                return StateChange(to_state=State.GAME_PREPARE,
                                   payload={"song_id": song_id, "return_to": entry})
        elif event.type is InputType.UP and event.key is Key.K5:
            self._k5_down_ms = None
        return None

    def update(self, now_ms: int):
        dt = 0 if self._last_ms is None else max(0, min(100, now_ms - self._last_ms))
        self._last_ms = now_ms
        self._now_ms = now_ms
        # 列表平滑滚动：SELECT_LIST_SCROLL_MS 内移动 1 栏
        if self._visual != self.index:
            step = dt / max(1, CONFIG.UI.SELECT_LIST_SCROLL_MS)
            if self._visual < self.index:
                self._visual = min(float(self.index), self._visual + step)
            else:
                self._visual = max(float(self.index), self._visual - step)
        if self._k5_down_ms is not None and now_ms - self._k5_down_ms >= CONFIG.TIMING.MENU_EXIT_HOLD_MS:
            self._k5_down_ms = None
            return StateChange(to_state=State.EXIT_CONFIRM)
        return None

    def render(self, fb: Framebuffer) -> None:
        fb.clear()
        ui = CONFIG.UI
        now = self._now_ms

        # 左侧静态信息
        frame = self.ctx.image(CONFIG.PATHS.MENU_COVER_FRAME)
        if frame:
            blit(fb, frame, *ui.SELECT_COVER_FRAME_POS)
        cover = self._cover_image()
        if cover:
            blit(fb, cover, *ui.SELECT_COVER_POS)

        meta = self._current_meta()
        draw_text(fb, self._marquee_text(meta.get("title", "RANDOM"), ui.SELECT_TITLE_MAX_CHARS, now),
                  self.ctx.font_3x4, *ui.SELECT_SONG_NAME_POS)
        artist = Marquee(meta.get("artist", ""), ui.SELECT_ARTIST_MAX_CHARS).visible(now)
        draw_text(fb, "Art:" + artist, self.ctx.font_3x4, *ui.SELECT_ARTIST_POS)
        chart_author = Marquee(meta.get("chart_author", ""), ui.SELECT_CHART_AUTHOR_MAX_CHARS).visible(now)
        draw_text_rotated_cw_top_left(fb, "Map:" + chart_author,
                                      self.ctx.font_3x4, *ui.SELECT_CHART_AUTHOR_POS)
        draw_text_rotated_cw_top_left(fb, "BPM:" + str(int(round(meta.get("bpm", 120))))[:ui.SELECT_BPM_MAX_CHARS],
                                      self.ctx.font_3x4, *ui.SELECT_BPM_POS)

        self._render_list(fb, now)

    # ---- 渲染辅助 ----

    def _current_meta(self) -> dict:
        song_id = self.entries[self.index]
        if song_id == "RANDOM" or self.app is None:
            return {"title": "RANDOM", "artist": "-", "chart_author": "-", "bpm": 120}
        pkg = self.app.catalog.get(song_id)
        if pkg is None:
            return {"title": song_id, "artist": "-", "chart_author": "-", "bpm": 120}
        return {"title": pkg.meta.title, "artist": pkg.meta.artist,
                "chart_author": pkg.meta.chart_author, "bpm": pkg.bpm}

    def _cover_image(self):
        song_id = self.entries[self.index]
        if self.app is None:
            return None
        if song_id == "RANDOM":
            return self.ctx.image(CONFIG.PATHS.MENU_RANDOM_COVER)
        pkg = self.app.catalog.get(song_id)
        if pkg is None:
            return None
        return self.ctx.image(pkg.meta.cover_path)

    def _marquee_text(self, text: str, slot: int, now_ms: int) -> str:
        return Marquee(text, slot).visible(now_ms)

    def _render_list(self, fb: Framebuffer, now_ms: int) -> None:
        ui = CONFIG.UI
        n = len(self.entries)
        visible = ui.SELECT_LIST_VISIBLE       # 8
        center = ui.SELECT_LIST_CURRENT_INDEX  # 4（0=最上，4=当前项，7=最下）
        v = self._visual
        first = int(v) - center - 1
        last = int(v) - center + visible + 1
        for i in range(max(0, first), min(n, last + 1)):
            s = center + (i - v)               # 该项对应的连续栏位（0..7）
            if s <= -1.0 or s >= visible:
                continue
            # 栏 0 在最上（y=57..64），栏 7 在最下（y=1..8）
            bar_bottom_y = int(round(57 - 8 * s))
            bar_left_x = 128 - ui.SELECT_LIST_BAR_W + 1
            if i == self.index:
                bar_left_x -= ui.SELECT_LIST_CURRENT_OFFSET_X
            rect_frame(fb, bar_left_x, bar_bottom_y,
                       bar_left_x + ui.SELECT_LIST_BAR_W - 1, bar_bottom_y + 8, 1)
            self._render_item(fb, i, bar_left_x, bar_bottom_y, now_ms)

    def _render_item(self, fb: Framebuffer, entry_idx: int, bx: int, by: int, now_ms: int) -> None:
        ui = CONFIG.UI
        song_id = self.entries[entry_idx]
        if song_id == "RANDOM":
            name = "RANDOM"
            best = None
        else:
            pkg = self.app.catalog.get(song_id) if self.app else None
            name = pkg.meta.title if pkg else song_id
            best = self.app.grade_store.get_best(song_id) if self.app else None

        # 歌曲名（最多 7 字符，3x4）
        name = Marquee(name, ui.SELECT_ITEM_NAME_MAX_CHARS).visible(now_ms)
        draw_text(fb, name, self.ctx.font_3x4, bx + ui.SELECT_ITEM_NAME_POS[0], by + ui.SELECT_ITEM_NAME_POS[1])
        if best is not None:
            score, status, grade = best
            draw_text(fb, format_score4(score), self.ctx.font_3x4,
                      bx + ui.SELECT_ITEM_SCORE_POS[0], by + ui.SELECT_ITEM_SCORE_POS[1])
            draw_text(fb, status, self.ctx.font_big,
                      bx + ui.SELECT_ITEM_STATUS_POS[0], by + ui.SELECT_ITEM_STATUS_POS[1])
            draw_text(fb, grade, self.ctx.font_big,
                      bx + ui.SELECT_ITEM_GRADE_POS[0], by + ui.SELECT_ITEM_GRADE_POS[1])
