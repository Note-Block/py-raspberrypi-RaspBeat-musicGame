"""歌曲目录扫描：建立有效歌曲列表（按 song_id 字典序），并提供 RANDOM 支持。"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional

from config import CONFIG
from .models import SongPackage
from .song_loader import LoadResult, load_song
from .validator import ValidationError

RANDOM_ENTRY = "RANDOM"


@dataclass
class SongCatalog:
    """有效歌曲目录（不含 RANDOM，RANDOM 是菜单虚拟项）。"""
    packages: List[SongPackage] = field(default_factory=list)
    errors: List[ValidationError] = field(default_factory=list)

    @property
    def song_ids(self) -> List[str]:
        return [p.song_id for p in self.packages]

    def get(self, song_id: str) -> Optional[SongPackage]:
        for p in self.packages:
            if p.song_id == song_id:
                return p
        return None

    def pick_random(self, rng: Optional[random.Random] = None) -> Optional[SongPackage]:
        """从有效歌曲中均匀随机选一首。RANDOM 自身不参与候选。"""
        if not self.packages:
            return None
        rng = rng or random.Random()
        return rng.choice(self.packages)


def build_catalog(
    song_dir: Optional[Path] = None,
    progress_callback: Optional[Callable[[float], None]] = None,
) -> SongCatalog:
    """扫描 song/，加载并验证所有候选歌曲目录，统一收集错误。"""
    song_dir = song_dir or CONFIG.PATHS.SONG_DIR
    catalog = SongCatalog()

    dirs = sorted(
        [d for d in song_dir.iterdir() if d.is_dir()],
        key=lambda d: d.name,
    )
    total = len(dirs)
    for i, d in enumerate(dirs):
        result: LoadResult = load_song(d.name)
        if result.package is not None:
            catalog.packages.append(result.package)
        catalog.errors.extend(result.errors)
        if progress_callback:
            progress_callback((i + 1) / total if total else 1.0)

    catalog.packages.sort(key=lambda p: p.song_id)
    return catalog
