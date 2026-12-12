"""Teaser din copertă + cartonaș de final editabil („SEE YOU SOON”), după planul din docs/superpowers/plans.
Uz: python teaser.py output/piesa card.png   -> output/piesa/teaser.mp4
make_teaser_base (apelat din run.py) scrie teaser_base.mp4, endcard_bg.jpg și endcard.json;
editorul din browser desenează cartonașul ca PNG transparent, iar export_teaser doar îl lipește (WYSIWYG)."""
import json
import re
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from canvas import ENCODE, ffmpeg

W, H = 1080, 1920
CARD_SEC, FADE_SEC = 3.0, 0.5


def default_card(title, date=None):
    title = re.split(r"\s*[|｜(\[]", title)[0].strip() or title   # "Melancolie | Music Video (OST ...)" -> "Melancolie"
    els = [
        {"id": "placa", "type": "box", "x": 0, "y": 1420, "w": 1080, "h": 300, "rotation": 0, "fill": "#000000", "opacity": 1},
        {"id": "titlu", "type": "text", "x": 60, "y": 1450, "w": 960, "h": 140, "rotation": 0, "text": "SEE YOU SOON",
         "font": "Arial Black", "size": 100, "color": "#ffffff", "align": "left", "bg": None},
        {"id": "piesa", "type": "text", "x": 60, "y": 1600, "w": 960, "h": 80, "rotation": 0, "text": title,
         "font": "Arial Black", "size": 52, "color": "#ffffff", "align": "left", "bg": None},
    ]
    if date:  # fără dată, sticker-ul nu apare
        els.append({"id": "data", "type": "text", "x": 780, "y": 1330, "w": 260, "h": 110, "rotation": 5, "text": date,
                    "font": "Arial Black", "size": 84, "color": "#000000", "align": "center", "bg": "#ffe14d"})
    return {"version": 1, "width": W, "height": H, "elements": els}


def make_teaser_base(cover, song, hook_start, out_dir, title, date=None, hook_len=15.0):
    out_dir = Path(out_dir)
    img = ImageOps.fit(Image.open(cover).convert("RGB"), (W, H))
    bg = ImageEnhance.Brightness(img.filter(ImageFilter.GaussianBlur(40))).enhance(0.7)
    bg.save(out_dir / "endcard_bg.jpg", quality=92)
    card = default_card(title, date)
    card["start"] = hook_len  # de unde apare cartonașul în teaser
    (out_dir / "endcard.json").write_text(json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
    total = hook_len + CARD_SEC
    with tempfile.TemporaryDirectory() as t:
        sharp = Path(t) / "c.jpg"
        img.resize((W * 2, H * 2)).save(sharp, quality=95)  # zoompan pe imagine mărită: fără tremur
        frames = int(hook_len * 30)
        graph = (
            f"[0:v]zoompan=z='1+0.08*on/{frames}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={W}x{H}:fps=30,"
            f"trim=0:{hook_len},setpts=PTS-STARTPTS,format=yuv420p[a];"
            f"[1:v]scale={W}:{H},fps=30,format=yuv420p[b];"
            f"[a][b]xfade=transition=fade:duration={FADE_SEC}:offset={hook_len - FADE_SEC}[v];"
            # muzica continuă după hook și se stinge pe cartonaș
            f"[2:a]loudnorm=I=-14:TP=-1,afade=t=out:st={hook_len}:d={CARD_SEC}[au]"
        )
        ffmpeg("-loop", "1", "-framerate", "30", "-t", f"{hook_len + 1}", "-i", str(sharp),
               "-loop", "1", "-framerate", "30", "-t", f"{CARD_SEC + FADE_SEC}", "-i", str(out_dir / "endcard_bg.jpg"),
               "-ss", f"{hook_start:.3f}", "-t", f"{total:.3f}", "-i", str(song),
               "-filter_complex", graph, "-map", "[v]", "-map", "[au]", *ENCODE, "-crf", "20",
               "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", str(out_dir / "teaser_base.mp4"))


def export_teaser(out_dir, card_png, dst=None):
    out_dir = Path(out_dir)
    png = Image.open(card_png)
    if png.size != (W, H) or png.mode != "RGBA":
        raise ValueError(f"cartonașul trebuie să fie PNG {W}x{H} cu transparență, e {png.size} {png.mode}")
    start = json.loads((out_dir / "endcard.json").read_text(encoding="utf-8")).get("start", 15.0)
    dst = dst or out_dir / "teaser.mp4"
    ffmpeg("-i", str(out_dir / "teaser_base.mp4"), "-loop", "1", "-i", str(card_png),
           "-filter_complex", f"[1:v]format=rgba,fade=t=in:st={start}:d=0.4:alpha=1[c];[0:v][c]overlay=shortest=1:format=auto,format=yuv420p[v]",
           "-map", "[v]", "-map", "0:a", *ENCODE, "-crf", "20", "-c:a", "copy", str(dst))
    return dst


if __name__ == "__main__":
    print(export_teaser(sys.argv[1], sys.argv[2]))
