"""结束界面截图：framebuffer 最近邻 4x -> 512x256 PNG -> song/<id>/score/。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import Image

from config import CONFIG
from render.framebuffer import Framebuffer, H, W


def framebuffer_to_image(fb: Framebuffer, scale: int = 4) -> Image.Image:
    """framebuffer -> 放大 scale 倍的 PIL 1-bit 图像（最近邻/硬边缘）。

    行序与屏幕一致：fb 行 0 = 屏幕顶部 = 图片第 0 行（上下不做翻转）。
    """
    img = Image.new("1", (W * scale, H * scale))
    px = img.load()
    for y in range(H):
        fy = y  # 屏幕从上到下逐行拷贝（镜像翻转：图片与屏幕同向）
        for x in range(W):
            v = fb.get_pixel_fb(x, fy)
            for dy in range(scale):
                for dx in range(scale):
                    px[x * scale + dx, y * scale + dy] = 1 if v else 0
    return img


def save_screenshot(fb: Framebuffer, song_id: str) -> Optional[Path]:
    """保存 512x256 截图，文件名 yyyymmddhhmmss.png，秒级冲突加 _1/_2。"""
    score_dir = CONFIG.PATHS.SONG_DIR / song_id / "score"
    score_dir.mkdir(parents=True, exist_ok=True)
    img = framebuffer_to_image(fb)
    base = datetime.now().strftime("%Y%m%d%H%M%S")
    name = f"{base}.png"
    path = score_dir / name
    suffix = 1
    while path.exists():
        path = score_dir / f"{base}_{suffix}.png"
        suffix += 1
    img.save(path)
    return path
