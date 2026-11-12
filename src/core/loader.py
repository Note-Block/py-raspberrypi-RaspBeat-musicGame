"""后台加载：歌曲目录 + 预览播放计划。

loading 画面要能一边加载一边动画，所以真正的解析放到后台线程；
后台线程只做纯 Python 工作（不碰 SPI/I2C），主线程照常渲染。
"""
from __future__ import annotations

import threading
from typing import Dict, List, Optional

from content.song_catalog import SongCatalog, build_catalog
from content.models import SongPackage
import game_log


class CatalogLoader:
    """后台加载歌曲目录与预览计划，主线程轮询进度（0.0~1.0）。"""

    def __init__(self, song_dir=None) -> None:
        self._song_dir = song_dir
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._progress = 0.0
        self._done = False
        self._error: Optional[BaseException] = None
        self.catalog: SongCatalog = SongCatalog()
        self.packages: List[SongPackage] = []
        self.plans: Dict[str, object] = {}

    # ---- 查询 ----

    @property
    def progress(self) -> float:
        with self._lock:
            return self._progress

    @property
    def done(self) -> bool:
        with self._lock:
            return self._done

    @property
    def error(self) -> Optional[BaseException]:
        return self._error

    # ---- 启动 ----

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="catalog-loader", daemon=True)
        self._thread.start()

    def join(self) -> None:
        """同步等待（测试 / 无动画模式）。"""
        self.start()
        if self._thread is not None:
            self._thread.join()

    def _set_progress(self, value: float) -> None:
        with self._lock:
            self._progress = max(self._progress, min(1.0, value))

    def _run(self) -> None:
        try:
            game_log.log_load_begin()
            # 1) 目录加载占 80%
            total_holder = {"total": 1}

            def on_song(frac: float) -> None:
                self._set_progress(0.80 * frac)

            self.catalog = build_catalog(song_dir=self._song_dir, progress_callback=on_song)
            self.packages = list(self.catalog.packages)
            game_log.log_load_scan_done(len(self.packages))
            for err in self.catalog.errors:
                game_log.log_load_song_error(err.path.name, err.description)
            for pkg in self.packages:
                game_log.log_load_song(
                    pkg.song_id, len(pkg.music_notes), len(pkg.chart_notes),
                    len(pkg.breaks), round(pkg.total_ms / 1000.0, 1))
            self._set_progress(0.80)

            # 2) 预览计划占 20%（每首歌一次 Voice 分配，切歌时零延迟）
            from audio.preview_music import build_plans
            total = max(1, len(self.packages))
            plans: Dict[str, object] = {}

            # build_plans 一次性算完；这里按歌拆分以便进度可见
            from audio.preview_music import build_plan, build_random_plan
            for i, pkg in enumerate(self.packages):
                plan = build_plan(pkg)
                plans[pkg.song_id] = plan
                game_log.log_load_plan(pkg.song_id, bool(plan and plan.valid))
                self._set_progress(0.80 + 0.18 * (i + 1) / total)
            rnd = build_random_plan()
            if rnd is not None:
                plans["RANDOM"] = rnd
                game_log.log_load_plan("RANDOM", bool(rnd and rnd.valid))
            self.plans = plans
            self._set_progress(1.0)
        except BaseException as exc:  # noqa: BLE001 - 后台线程不能静默死掉
            self._error = exc
            game_log.log_load_crash(str(exc))
        finally:
            with self._lock:
                self._done = True
