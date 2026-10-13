"""字体管理：加载单个字符 PNG，按字符名索引。"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from config import CONFIG
from .image import Bitmap, load_bitmap


def char_filename(ch: str) -> str:
    """字符 -> 字体 PNG 文件名（特殊字符用安全名，小写字母加后缀避免大小写冲突）。"""
    if "a" <= ch <= "z":
        return ch + "_.png"
    return CONFIG.FONTS.CHAR_FILENAME.get(ch, ch) + ".png"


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
            path = self.font_dir / char_filename(ch)
            if path.exists():
                self._glyphs[ch] = load_bitmap(path)
            else:
                self._glyphs[ch] = Bitmap.blank(self.width, self.height)
        self._loaded = True

    def glyph(self, ch: str) -> Optional[Bitmap]:
        self.load()
        return self._glyphs.get(ch)
