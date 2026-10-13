"""生成占位资源（PNG 字体/图标 + 占位 MIDI）。

资源尚未绘制，此脚本生成 1-bit 纯黑白占位图，后续由真实美术资源替换。
运行：python tools/generate_placeholder_assets.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import mido
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "res"
sys.path.insert(0, str(ROOT / "src"))
from config import CONFIG  # noqa: E402


def char_filename(ch: str) -> str:
    if "a" <= ch <= "z":
        return ch + "_.png"
    return CONFIG.FONTS.CHAR_FILENAME.get(ch, ch) + ".png"


def save_1bit(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("1").save(path)


def text_image(text: str, w: int, h: int) -> Image.Image:
    """把文本渲染成 w x h 的 1-bit 位图（尽量铺满）。"""
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=max(h, 10))
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    if tw <= 0 or th <= 0:
        return img
    # 居中绘制
    d.text((-bbox[0], -bbox[1]), text, fill=255, font=font)
    return img.resize((w, h), Image.NEAREST).point(lambda v: 255 if v > 127 else 0)


def border(w: int, h: int, thickness: int = 1) -> Image.Image:
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w - 1, h - 1], outline=255, width=thickness)
    return img


def filled(w: int, h: int) -> Image.Image:
    return Image.new("L", (w, h), 255)


def checker(w: int, h: int) -> Image.Image:
    img = Image.new("L", (w, h), 0)
    for y in range(h):
        for x in range(w):
            if (x + y) % 2 == 0:
                img.putpixel((x, y), 255)
    return img


# ---- 字体 ----

FONT_3X4 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789,.-_:/%?!"
FONT_BIG = "PFCLSABCD"
FONT_SCORE_BIG = "ABCD"
FONT_SCORE_NUM = "0123456789"


def make_glyph(char: str, w: int, h: int) -> Image.Image:
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=max(8, h * 2))
    d.text((0, -1), char, fill=255, font=font)
    img = img.resize((w, h), Image.NEAREST).point(lambda v: 255 if v > 80 else 0)
    # 保证非空：若全空则画一条斜线
    if img.getextrema()[1] == 0:
        for i in range(min(w, h)):
            img.putpixel((i, (i * 3) % h), 255)
    return img


def gen_fonts() -> None:
    for ch in FONT_3X4:
        save_1bit(make_glyph(ch, 3, 4), RES / "font" / "3x4Font" / char_filename(ch))
    for ch in FONT_BIG:
        save_1bit(make_glyph(ch, 5, 5), RES / "font" / "BigFont" / char_filename(ch))
    for ch in FONT_SCORE_BIG:
        save_1bit(make_glyph(ch, 11, 14), RES / "font" / "scoreBigFont" / char_filename(ch))
    for ch in FONT_SCORE_NUM:
        save_1bit(make_glyph(ch, 5, 9), RES / "font" / "scoreNumFont" / char_filename(ch))


# ---- 图标 ----

def gen_images() -> None:
    save_1bit(text_image("LOADING", 48, 8), RES / "load" / "loadImg.png")
    save_1bit(border(127, 4), RES / "load" / "loadbar.png")

    save_1bit(text_image("RASPBEAT", 92, 16), RES / "title" / "title.png")
    save_1bit(text_image("PRESS ANY KEY", 88, 8), RES / "title" / "pressAnyKey.png")

    save_1bit(border(50, 50), RES / "menu" / "coverFrame.png")

    save_1bit(border(56, 4), RES / "game" / "health.png")
    save_1bit(border(126, 3), RES / "game" / "songTime.png")

    save_1bit(text_image("PAUSED", 34, 8), RES / "pause" / "pauseTitle.png")
    save_1bit(text_image("CONTINUED REPLAY BACK", 72, 22), RES / "pause" / "option.png")
    # 箭头：向右小三角
    arrow = Image.new("L", (6, 6), 0)
    d = ImageDraw.Draw(arrow)
    d.polygon([(0, 3), (5, 0), (5, 6)], fill=255)
    save_1bit(arrow, RES / "pause" / "checkArrow.png")

    save_1bit(border(56, 4), RES / "score" / "health.png")
    for ch in ("P", "F", "C", "L"):
        save_1bit(text_image(ch, 12, 8), RES / "score" / "stat" / f"{ch}.png")

    save_1bit(text_image("EXIT?", 72, 8), RES / "exit" / "exitTitle.png")
    save_1bit(text_image("K1-K4 EXIT  K5 BACK", 88, 8), RES / "exit" / "pressKey.png")


# ---- 占位 MIDI ----

def gen_midi(path: Path, notes, tempo: int = 500000, tpq: int = 96) -> None:
    """notes: [(midi_note, duration_beats), ...] 简单旋律。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    mid = mido.MidiFile(ticks_per_beat=tpq)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))
    for i, (note, dur) in enumerate(notes):
        track.append(mido.Message("note_on", note=note, velocity=100, time=0))
        track.append(mido.Message("note_off", note=note, velocity=64, time=int(dur * tpq)))
    mid.save(path)


def gen_midis() -> None:
    gen_midi(RES / "title" / "titleMusic.mid", [
        (60, 1), (64, 1), (67, 1), (72, 2), (67, 1), (64, 1), (60, 2),
    ])
    gen_midi(RES / "menu" / "checkRandom.mid", [
        (72, 0.5), (76, 0.5), (79, 0.5), (84, 1), (79, 0.5), (76, 0.5), (72, 1),
    ])
    gen_midi(RES / "score" / "complete.mid", [
        (72, 0.5), (76, 0.5), (79, 0.5), (84, 1.5), (79, 0.5), (84, 2),
    ])
    gen_midi(RES / "score" / "fail.mid", [
        (72, 1), (70, 1), (68, 1), (64, 2), (60, 2),
    ], tempo=400000)


def main() -> None:
    gen_fonts()
    gen_images()
    gen_midis()
    print("placeholder assets generated under", RES)


if __name__ == "__main__":
    main()
