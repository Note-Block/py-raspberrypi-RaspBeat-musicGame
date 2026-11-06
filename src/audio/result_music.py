"""兼容层：结算 BGM 播放器已并入 audio/loop_music.py 的 LoopMusicPlayer。

保留本模块名以免旧脚本/测试导入失败。
"""
from __future__ import annotations

from .loop_music import LoopMusicPlayer

ResultMusicPlayer = LoopMusicPlayer

__all__ = ["LoopMusicPlayer", "ResultMusicPlayer"]
