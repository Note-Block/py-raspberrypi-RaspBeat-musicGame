"""歌曲 JSON 元数据解析。不读取 BPM。"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class SongMetadata:
    title: str
    artist: str
    chart_author: str
    preview_start_ms: int
    preview_end_ms: Optional[int] = None   # 旧字段；预览已改为「预览点→曲终」，可省略


def parse_metadata(json_path: Path) -> SongMetadata:
    """读取歌曲 JSON，返回展示元数据。JSON 无 BPM。"""
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    pe = data.get("preview_end_ms")
    return SongMetadata(
        title=data["title"],
        artist=data["artist"],
        chart_author=data["chart_author"],
        preview_start_ms=int(data["preview_start_ms"]),
        preview_end_ms=int(pe) if pe is not None else None,
    )
