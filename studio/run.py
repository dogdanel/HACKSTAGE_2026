"""Etapa 5: orchestrator. Pune în input/ o piesă, versurile, un video, coperta și postari.txt, apoi:
    python run.py                # caută singur refrenul
    python run.py --start 1:43   # dacă vrei să alegi tu unde începe refrenul
    python run.py URL            # descarcă piesa de pe YouTube în input/ și o procesează
Rezultatul ajunge în output/<nume_piesă>/."""
import argparse
import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from canvas import detect_bars, find_framing, make_canvas, video_duration
from download import download
from captions import to_markdown, write_captions
from carousel import make_carousel
from hook import cut_hooks
from ugc import make_ugc
from teaser import make_teaser_base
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
    for kind, makes in [("video", "Canvas și clipul UGC"), ("cover", "caruselul și teaser-ul"), ("lyrics", "caruselul, versurile din UGC și descrierile")]:
        if not found[kind]:
            print(f"! lipsește {kind}: sar peste {makes}")
    return found


def main(inp, out_root, start=None, momente=3, variante=True, data=None, greutati=None):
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

    # Momentul 1 = hook-ul principal (cu variante); 2..n = alte bucăți bune din piesă, doar cu clip UGC normal.
    hooks = cut_hooks(f["audio"], [out / "hook.wav"] + [out / f"hook_{k}.wav" for k in range(2, momente + 1)],
                      start=start, weights=greutati)
    hook = hooks[0]
    print("hook: " + str(hook) + "".join(f"\nmoment {k}: {h['start']}s" for k, h in enumerate(hooks[1:], 2)))
    for k in range(1, len(hooks) + 1):
        normalize(out / ("hook.wav" if k == 1 else f"hook_{k}.wav"))
    if variante:
        make_variants(out / "hook.wav", out)
    if f["video"]:
        vdur = video_duration(f["video"])
        # Dacă video-ul e clipul oficial (aceeași durată ca piesa) fiecare moment are imaginea lui; altfel de la început.
        vstarts = [h["start"] if vdur >= h["start"] + h["length"] else 0.0 for h in hooks]
        bars = detect_bars(f["video"], vstarts[0])
        if bars:
            print(f"bare (negre/albe) scoase: păstrez crop={bars}")
        with ThreadPoolExecutor(len(hooks)) as pool:
            framings = list(pool.map(lambda v: find_framing(f["video"], v, hook["length"], bars), vstarts))
        print("încadrare: " + ("urmărește artistul (Kalman, pe fiecare shot)" if framings[0] else "centru (nicio față clară)"))
        clip = (f["video"], f["lyrics"], hook["start"], vstarts[0], bars, framings[0])
        # Filtrele ffmpeg merg mai mult pe un singur nucleu: toate clipurile se randează în paralel.
        with ThreadPoolExecutor(os.cpu_count() or 4) as render:
            jobs = [
                render.submit(make_canvas, f["video"], out / "canvas.mp4", vstarts[0], bars, framings[0]),
                render.submit(make_ugc, clip[0], out / "hook.wav", clip[1], out / "ugc.mp4", *clip[2:]),
            ]
            jobs += [render.submit(make_ugc, f["video"], out / f"hook_{k}.wav", f["lyrics"], out / f"ugc_{k}.mp4",
                                   h["start"], vstarts[k - 1], bars, framings[k - 1])
                     for k, h in enumerate(hooks[1:], 2)]
            for job in jobs:
                job.result()  # ridică eroarea dacă vreun clip a eșuat
    if f["cover"] and f["lyrics"]:
        make_carousel(f["cover"], f["lyrics"], out)
    if f["cover"]:  # teaser din copertă: hook-ul + cartonaș „SEE YOU SOON” editabil în browser
        make_teaser_base(f["cover"], f["audio"], hook["start"], out, f["audio"].stem.split(" - ", 1)[-1], data, hook["length"])
        print("teaser: teaser_base.mp4 + cartonaș editabil (endcard.json)")
    (out / "hook.json").write_text(json.dumps({**hook, "momente": hooks}))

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


def weights(text):
    """'0.4,0.2,0.4' (energie, lovituri, repetare) sau un gen din genuri.json, ex. 'manele' -> (0.4, 0.2, 0.4)"""
    genuri = json.loads((HERE / "genuri.json").read_text(encoding="utf-8"))
    if text in genuri:
        return tuple(genuri[text][k] for k in ("energie", "lovituri", "repetare"))
    w = tuple(float(x) for x in text.split(","))
    if len(w) != 3 or min(w) < 0 or max(w) > 1 or sum(w) <= 0:
        raise argparse.ArgumentTypeError(f"vreau 3 numere între 0 și 1, nu toate 0, sau un gen: {', '.join(genuri)}")
    return w


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Generează pachetul de conținut din input/.")
    ap.add_argument("url", nargs="?", help="link YouTube (opțional); altfel folosește ce e deja în input/")
    ap.add_argument("--start", type=seconds, help="unde începe refrenul, ex. 1:43 (altfel îl caută singur)")
    ap.add_argument("--momente", type=int, default=3, help="câte bucăți din piesă primesc clip UGC (implicit 3)")
    ap.add_argument("--data", help="data lansării pe sticker-ul din teaser, ex. 05.03")
    ap.add_argument("--fara-variante", action="store_true", help="fără variantele slowed + reverb și sped up")
    ap.add_argument("--greutati", type=weights, help="ce contează la alegerea hook-ului: 'energie,lovituri,repetare' "
                                                      "(ex. 0.4,0.2,0.4) sau un gen din genuri.json (manele, trap, rap)")
    ap.add_argument("--input", type=Path, default=HERE / "input")
    ap.add_argument("--output", type=Path, default=HERE / "output")
    a = ap.parse_args()
    if a.url:
        try:
            download(a.url, a.input)
        except Exception as e:  # yt_dlp.DownloadError și erorile de rețea
            sys.exit(f"\n! Descărcarea a eșuat: {str(e).splitlines()[-1][:200]}\n"
                     "  Rulează din nou aceeași comandă: continuă de unde a rămas.")
    main(a.input, a.output, a.start, max(1, a.momente), not a.fara_variante, a.data, a.greutati)
