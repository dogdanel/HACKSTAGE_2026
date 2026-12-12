"""Descarcă o piesă (clip + audio) de pe YouTube etc. în input/. Uz: python download.py URL
Folosește-l doar pentru piese pe care ai dreptul să le prelucrezi și să le postezi."""
import shutil
import sys
from pathlib import Path

import yt_dlp

from canvas import FFMPEG, ffmpeg

MEDIA = (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".mp4", ".mov", ".m4v", ".webm")


def progress(d, last={}):
    """Câte o linie la fiecare 5%: fără ea, descărcarea e tăcută minute întregi (quiet + noprogress)."""
    if d["status"] != "downloading":
        return
    total = d.get("total_bytes") or d.get("total_bytes_estimate")
    pct = int(100 * d.get("downloaded_bytes", 0) / total) if total else 0
    kind = "audio" if d.get("info_dict", {}).get("vcodec") in (None, "none") else "video"
    if last.get(kind, -5) + 5 <= pct or (pct >= 100 > last.get(kind, 0)):
        last[kind] = pct
        speed, eta = d.get("speed"), d.get("eta")
        print(f"descarc {kind}: {pct}% din {total / 2**20:.1f} MiB"
              + (f" · {speed / 2**20:.2f} MiB/s" if speed else "") + (f" · rămas {eta // 60}:{eta % 60:02d}" if eta else ""), flush=True)


def download(url, folder):
    folder = Path(folder)
    # Piesa veche nu se șterge: se mută în input/vechi/, pe care run.py nu-l citește.
    old = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in MEDIA]
    if old:
        (folder / "vechi").mkdir(exist_ok=True)
        for p in old:
            shutil.move(p, folder / "vechi" / p.name)
    opts = {
        # H.264 întâi: AV1 (des pe YouTube) se decodează de ~10x mai greu și încetinește Canvas/UGC.
        "format": "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(folder / "%(title).80s.%(ext)s"),
        "ffmpeg_location": FFMPEG,
        "noplaylist": True,
        "quiet": True,
        "noprogress": True,
        "progress_hooks": [progress],
        "concurrent_fragment_downloads": 4,  # descarcă bucățile clipului în paralel
        # YouTube mai taie conexiunea pe clipuri mari: reîncearcă și continuă din fișierul .part.
        "retries": 10,
        "fragment_retries": 10,
        "continuedl": True,
        # YouTube cere un runtime JavaScript; fără el descărcarea e de câteva ori mai lentă.
        "js_runtimes": {"deno": {}, "node": {}},
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url)
    if "entries" in info:  # căutare (ytsearch1:...) sau playlist: luăm primul rezultat
        info = info["entries"][0]
    video = Path(info["requested_downloads"][0]["filepath"])
    audio = video.with_suffix(".mp3")
    ffmpeg("-i", str(video), "-vn", "-q:a", "2", str(audio))
    print(f"descărcat: {info.get('title')} ({info.get('duration')}s)")
    return audio, video


if __name__ == "__main__":
    print(*download(sys.argv[1], Path(__file__).parent / "input"), sep="\n")
