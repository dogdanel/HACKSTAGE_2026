"""Etapa 3b: carusel din versuri. Uz: python carousel.py coperta.jpg versuri.txt out_dir"""
import re
import sys
import textwrap
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

SLIDE = (1080, 1350)  # 4:5, formatul de carusel Instagram
LRC_TAG = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
FONTS = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def parse_lyrics(text):
    """Listă de (timp_sec sau None, vers). Acceptă .txt simplu sau .lrc cu [mm:ss.xx]."""
    out = []
    for raw in text.splitlines():
        tags = LRC_TAG.findall(raw)
        line = LRC_TAG.sub("", raw).strip()
        if not line or (line.startswith("[") and line.endswith("]")):  # rânduri goale, [Refren] etc.
            continue
        t = int(tags[0][0]) * 60 + float(tags[0][1]) if tags else None
        out.append((t, line))
    return out


def best_lines(lines, n=5):
    """Versurile care se repetă (refrenul) câștigă; la egalitate, cele de ~40 caractere (încap pe slide)."""
    counts = Counter(l.lower() for l in lines)
    uniq = list({l.lower(): l for l in reversed(lines)}.values())[::-1]  # dedupe, păstrează ordinea
    top = sorted(uniq, key=lambda l: (counts[l.lower()], -abs(len(l) - 40)), reverse=True)[:n]
    return sorted(top, key=lambda l: [x.lower() for x in lines].index(l.lower()))


def font(size):
    for path in FONTS:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def draw_text(img, text, size=72):
    d = ImageDraw.Draw(img)
    d.multiline_text((img.width / 2, img.height / 2), textwrap.fill(text, 20), font=font(size),
                     fill="white", anchor="mm", align="center", spacing=18,
                     stroke_width=4, stroke_fill="black")
    return img


def make_carousel(cover, lyrics_path, out_dir, n=5):
    lines = best_lines([l for _, l in parse_lyrics(Path(lyrics_path).read_text(encoding="utf-8"))], n)
    base = ImageEnhance.Brightness(ImageOps.fit(Image.open(cover).convert("RGB"), SLIDE)).enhance(0.45)
    paths = []
    for i, line in enumerate(lines, 1):
        p = Path(out_dir) / f"slide_{i}.jpg"
        draw_text(base.copy(), line).save(p, quality=92)
        paths.append(p)
    return paths


if __name__ == "__main__":
    print(*make_carousel(sys.argv[1], sys.argv[2], sys.argv[3]), sep="\n")
