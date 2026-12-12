"""Etapa 5: orchestrator. Pune în input/ o piesă, versurile, un video, coperta și postari.txt, apoi:
    python run.py                # caută singur refrenul
    python run.py --start 1:43   # dacă vrei să alegi tu unde începe refrenul
    python run.py URL            # descarcă piesa de pe YouTube în input/ și o procesează
Rezultatul ajunge în output/<nume_piesă>/."""
import argparse
import json
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from canvas import detect_bars, find_framing, make_canvas, video_duration
from download import download
from captions import to_markdown, write_captions
from carousel import make_carousel
from hook import cut_hook
from ugc import make_ugc
from variants import make_variants, normalize

HERE = Path(__file__).parent
KINDS = {
    "audio": (".mp3", ".wav", ".m4a", ".flac", ".ogg"),
    "video": (".mp4", ".mov", ".m4v", ".webm"),
    "cover": (".jpg", ".jpeg", ".png", ".webp"),
    "lyrics": (".lrc", ".txt"),
}


def find_inputs(folder):
    files = sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))
    posts = folder / "postari.txt"
    found = {"posts": posts if posts.exists() else None}
    for kind, exts in KINDS.items():
        match = [p for p in files if p.suffix.lower() in exts and p != posts]
        if len(match) > 1:
            raise SystemExit(f"input/: aștept un singur fișier {kind}, am găsit {[p.name for p in match]}")
        found[kind] = match[0] if match else None
    if not found["audio"]:
        raise SystemExit(f"input/: pune piesa aici {KINDS['audio']}")
    for kind, makes in [("video", "Canvas și clipul UGC"), ("cover", "caruselul"), ("lyrics", "caruselul, versurile din UGC și descrierile")]:
        if not found[kind]:
            print(f"! lipsește {kind}: sar peste {makes}")
    return found


def main(inp, out_root, start=None):
    t0 = time.time()
    f = find_inputs(inp)
    out = out_root / f["audio"].stem
    shutil.rmtree(out, ignore_errors=True)  # doar rezultatele piesei curente, nu și ale altor piese
    out.mkdir(parents=True)

    # LLM-ul e cel mai lent pas și nu depinde de restul: îl pornim în paralel.
    pool = ThreadPoolExecutor(1)
    captions = None
    if f["posts"] and f["lyrics"]:
        captions = pool.submit(write_captions, f["lyrics"].read_text(encoding="utf-8"),
                               f["posts"].read_text(encoding="utf-8"))
    elif not f["posts"]:
        print("! lipsește input/postari.txt: sar peste descrieri")

    hook = cut_hook(f["audio"], out / "hook.wav", start=start)
    print(f"hook: {hook}")
    normalize(out / "hook.wav")
    make_variants(out / "hook.wav", out)
    # Dacă video-ul e clipul oficial (aceeași durată ca piesa) pornim din hook; altfel de la început.
    if f["video"]:
        vstart = hook["start"] if video_duration(f["video"]) >= hook["start"] + hook["length"] else 0.0
        bars = detect_bars(f["video"], vstart)
        if bars:
            print(f"bare (negre/albe) scoase: păstrez crop={bars}")
        framing = find_framing(f["video"], vstart, hook["length"], bars)
        print("încadrare: " + ("urmărește artistul (Kalman, pe fiecare shot)" if framing else "centru (nicio față clară)"))
        make_canvas(f["video"], out / "canvas.mp4", vstart, bars, framing)
        make_ugc(f["video"], out / "hook.wav", f["lyrics"], out / "ugc.mp4", hook["start"], vstart, bars, framing)
    if f["cover"] and f["lyrics"]:
        make_carousel(f["cover"], f["lyrics"], out)
    (out / "hook.json").write_text(json.dumps(hook))

    if captions:
        try:
            c = captions.result()
            (out / "descrieri.md").write_text(to_markdown(c), encoding="utf-8")
            (out / "descrieri.json").write_text(json.dumps(c.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:  # restul pachetului e deja salvat; nu-l pierdem din cauza API-ului
            print(f"! descrierile au eșuat: {e}")
    print(f"gata în {time.time() - t0:.1f}s -> {out}")
    for p in sorted(out.iterdir()):
        print("  ", p.name)


def seconds(text):
    """'1:43' sau '103' -> 103.0"""
    m, _, s = text.rpartition(":")
    return int(m or 0) * 60 + float(s)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Generează pachetul de conținut din input/.")
    ap.add_argument("url", nargs="?", help="link YouTube (opțional); altfel folosește ce e deja în input/")
    ap.add_argument("--start", type=seconds, help="unde începe refrenul, ex. 1:43 (altfel îl caută singur)")
    ap.add_argument("--input", type=Path, default=HERE / "input")
    ap.add_argument("--output", type=Path, default=HERE / "output")
    a = ap.parse_args()
    if a.url:
        try:
            download(a.url, a.input)
        except Exception as e:  # yt_dlp.DownloadError și erorile de rețea
            sys.exit(f"\n! Descărcarea a eșuat: {str(e).splitlines()[-1][:200]}\n"
                     "  Rulează din nou aceeași comandă: continuă de unde a rămas.")
    main(a.input, a.output, a.start)
