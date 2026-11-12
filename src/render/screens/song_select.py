"""歌曲选择界面：左侧歌曲信息 + 右侧 8 项滚动列表 + RANDOM + 预览。"""
from __future__ import annotations

import random
from typing import List, Optional

from config import CONFIG
import game_log
from core.events import StateChange
from content.models import InputType, Key, State
from render.framebuffer import Framebuffer
from render.image import blit
from render.marquee import Marquee
from render.primitives import rect_frame
from render.text_layout import draw_text, draw_text_rotated_cw_top_left, draw_text_top_right
from .base import ScreenBase
from .util import format_score4


def _quintic_out(u: float) -> float:
    """QUINTIC_OUT 缓动（快->慢减速）：1-(1-u)^5。"""
    u = max(0.0, min(1.0, u))
    return 1.0 - (1.0 - u) ** 5


class SongSelectScreen(ScreenBase):
    def __init__(self, ctx, app=None):
        super().__init__(ctx, app)
        self.index = 0
        self._visual = 0.0            # 列表滚动动画的连续位置（单位=栏）
        # 列表滚动 tween（QUINTIC_OUT）：from -> target，target=None 表示已到位
        self._visual_target: Optional[int] = None
        self._visual_from = 0.0
        self._visual_start_ms = 0
        # 选中行左滑 tween：entry_idx -> [from_val, start_ms, target_val]（0=未选中，1=左移到位）
        self._sel_index: Optional[int] = None
        self._sel_tween = {}
        self._held = set()            # 当前按住的键（用于滚动动画结束瞬间的连续滚动检测）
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
        # 返回时默认选中：RANDOM 关卡返回选 RANDOM；实际歌曲返回选该歌曲
        ret = kwargs.get("return_to") if isinstance(kwargs, dict) else None
        if ret:
            try:
                self.index = self.entries.index(ret)
            except ValueError:
                self.index = 0
        self._visual = float(self.index)
        self._visual_target = None
        self._sel_index = None
        self._sel_tween = {}
        self._held = set()
        game_log.log_menu_enter(len(self.entries))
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

    @property
    def _is_scrolling(self) -> bool:
        """滚动动画进行中（含 index 已变但 tween 尚未起步的那一帧）。"""
        return self._visual_target is not None or self._visual != self.index

    def _scroll_by(self, delta: int) -> bool:
        """按方向移动一行。禁止越界、不循环；成功返回 True。"""
        new = self.index + delta
        if new < 0 or new >= len(self.entries):
            return False
        self.index = new
        self._start_preview()
        game_log.log_menu_select(new + 1, len(self.entries), self.entries[new])
        return True

    def handle_event(self, event) -> Optional[StateChange]:
        if event.type is InputType.DOWN:
            self._held.add(event.key)
            if event.key is Key.K1:
                # 动画优先：滚动动画播放期间按键无效
                if not self._is_scrolling:
                    self._scroll_by(-1)
            elif event.key is Key.K4:
                if not self._is_scrolling:
                    self._scroll_by(1)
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
                if entry == "RANDOM":
                    game_log.log_menu_random_pick(song_id)
                game_log.log_menu_confirm(song_id)
                # return_to 记录「菜单里选中的是哪一项」，用于从关卡返回时恢复选中
                return StateChange(to_state=State.GAME_PREPARE,
                                   payload={"song_id": song_id, "return_to": entry})
        elif event.type is InputType.UP:
            self._held.discard(event.key)
            if event.key is Key.K5:
                self._k5_down_ms = None
        return None

    def update(self, now_ms: int):
        self._now_ms = now_ms

        # 列表滚动：QUINTIC_OUT 缓动，时长 SELECT_LIST_SCROLL_MS；
        # 连按改变目标时从当前位置重新起跑（不跳变）
        if self._visual_target is None:
            if self._visual != self.index:
                self._visual_target = self.index
                self._visual_from = self._visual
                self._visual_start_ms = now_ms
        elif self._visual_target != self.index:
            self._visual_from = self._visual
            self._visual_start_ms = now_ms
            self._visual_target = self.index
        if self._visual_target is not None:
            u = (now_ms - self._visual_start_ms) / max(1, CONFIG.UI.SELECT_LIST_SCROLL_MS)
            if u >= 1.0:
                self._visual = float(self._visual_target)
                self._visual_target = None
                # 动画结束瞬间检测一次：此刻仍按住 K4/K1 则继续向对应方向滚动
                if Key.K4 in self._held:
                    self._scroll_by(1)
                elif Key.K1 in self._held:
                    self._scroll_by(-1)
            else:
                self._visual = (self._visual_from
                                + (self._visual_target - self._visual_from) * _quintic_out(u))

        # 选中行左滑动画：与列表滚动同时长（300ms）、同缓动（QUINTIC_OUT）
        if self._sel_index != self.index:
            old = self._sel_index
            self._sel_index = self.index
            if old is not None:
                self._begin_sel_tween(old, 0.0)   # 原选中行滑回
            self._begin_sel_tween(self.index, 1.0)  # 新选中行滑出

        if self._k5_down_ms is not None and now_ms - self._k5_down_ms >= CONFIG.TIMING.MENU_EXIT_HOLD_MS:
            self._k5_down_ms = None
            game_log.log_menu_exit_hold()
            return StateChange(to_state=State.EXIT_CONFIRM)
        return None

    # ---- 选中行左滑 tween ----

    def _begin_sel_tween(self, idx: int, target: float) -> None:
        t = self._sel_tween.get(idx)
        if t is not None:
            cur = self._resolved_sel(t)
        else:
            cur = 1.0 if target == 0.0 else 0.0
        self._sel_tween[idx] = [cur, self._now_ms, target]

    def _resolved_sel(self, t) -> float:
        u = (self._now_ms - t[1]) / max(1, CONFIG.UI.SELECT_LIST_SCROLL_MS)
        if u >= 1.0:
            return t[2]
        return t[0] + (t[2] - t[0]) * _quintic_out(u)

    def _sel_value(self, idx: int) -> float:
        """选中行左滑值：0=未左移，1=左移 SELECT_LIST_CURRENT_OFFSET_X 像素。"""
        t = self._sel_tween.get(idx)
        if t is None:
            return 0.0
        return self._resolved_sel(t)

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

    def _row_name(self, name: str, entry_idx: int, now_ms: int) -> str:
        """列表行歌曲名：只有选中的行才滚动（超长时），其余直接截断。"""
        slot = CONFIG.UI.SELECT_ITEM_NAME_MAX_CHARS
        if entry_idx == self.index:
            return Marquee(name, slot).visible(now_ms)
        return name[:slot]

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
            # 选中行左滑/滑回动画（QUINTIC_OUT，与列表滚动同时长）：
            # 选中行 0->OFFSET_X 滑出；被取消选中的行 OFFSET_X->0 滑回
            slide = int(round(self._sel_value(i) * ui.SELECT_LIST_CURRENT_OFFSET_X))
            bar_left_x -= slide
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

        # 歌曲名（最多 7 字符，3x4）：只有选中的行才做字符滚动，其余直接截断
        draw_text(fb, self._row_name(name, entry_idx, now_ms), self.ctx.font_3x4,
                  bx + ui.SELECT_ITEM_NAME_POS[0], by + ui.SELECT_ITEM_NAME_POS[1])
        if best is not None:
            score, status, grade = best
            draw_text(fb, format_score4(score), self.ctx.font_3x4,
                      bx + ui.SELECT_ITEM_SCORE_POS[0], by + ui.SELECT_ITEM_SCORE_POS[1])
            draw_text(fb, status, self.ctx.font_big,
                      bx + ui.SELECT_ITEM_STATUS_POS[0], by + ui.SELECT_ITEM_STATUS_POS[1])
            draw_text(fb, grade, self.ctx.font_big,
                      bx + ui.SELECT_ITEM_GRADE_POS[0], by + ui.SELECT_ITEM_GRADE_POS[1])
