"""字体管理：加载单个字符 PNG，按字符名索引。"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from .image import Bitmap, load_bitmap


class Font:
    def __init__(self, font_dir: Path, width: int, height: int, chars: str) -> None:
        self.font_dir = font_dir
        self.width = width
        self.height = height
        self.chars = chars
        self._glyphs: Dict[str, Bitmap] = {}
        self._loaded = False

    def load(self) -> None:
        if self._loaded:
            return
        for ch in self.chars:
            path = self.font_dir / f"{ch}.png"
            if path.exists():
                self._glyphs[ch] = load_bitmap(path)
            else:
                self._glyphs[ch] = Bitmap.blank(self.width, self.height)
        self._loaded = True

    def glyph(self, ch: str) -> Optional[Bitmap]:
        self.load()
        return self._glyphs.get(ch)
