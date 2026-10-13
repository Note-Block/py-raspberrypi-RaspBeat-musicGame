"""歌曲 JSON 元数据解析。不读取 BPM。"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SongMetadata:
    title: str
    artist: str
    chart_author: str
    preview_start_ms: int
    preview_end_ms: int


def parse_metadata(json_path: Path) -> SongMetadata:
    """读取歌曲 JSON，返回展示元数据。JSON 无 BPM。"""
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return SongMetadata(
        title=data["title"],
        artist=data["artist"],
        chart_author=data["chart_author"],
        preview_start_ms=int(data["preview_start_ms"]),
        preview_end_ms=int(data["preview_end_ms"]),
    )
