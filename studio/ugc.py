"""Etapa 3c: clip UGC vertical cu audio + versuri. Uz: python ugc.py video.mp4 hook.wav versuri.lrc out.mp4 hook_start"""
import sys
import tempfile
from pathlib import Path

import soundfile as sf
from PIL import Image

from canvas import ENCODE, detect_bars, ffmpeg, find_framing, vertical
from carousel import best_lines, draw_text, parse_lyrics


def timed_lines(lyrics, start, length):
    """[(de_la, până_la, vers)] relativ la clip. Cu .lrc folosește timpii reali, altfel împarte egal."""
    lyr = parse_lyrics(lyrics)
    timed = [(t - start, l) for t, l in lyr if t is not None and start <= t < start + length]
    if not timed:  # shortcut: fără timestamp-uri sincronizarea e aproximativă; dă un .lrc pentru sincron real
        picked = best_lines([l for _, l in lyr], 4)
        step = length / max(len(picked), 1)
        timed = [(i * step, l) for i, l in enumerate(picked)]
    ends = [t for t, _ in timed[1:]] + [length]
    return [(a, b, l) for (a, l), b in zip(timed, ends)]


def make_ugc(video, audio, lyrics_path, dst, hook_start=0.0, video_start=0.0, bars=None, framing=None):
    length = sf.info(audio).duration
    lyrics = Path(lyrics_path).read_text(encoding="utf-8") if lyrics_path else ""
    lines = timed_lines(lyrics, hook_start, length)
    with tempfile.TemporaryDirectory() as tmp:
        inputs, graph, last = [], [f"[0:v]{vertical(bars, framing)}[v0]"], "v0"
        for i, (a, b, text) in enumerate(lines, 1):
            png = Path(tmp) / f"{i}.png"
            draw_text(Image.new("RGBA", (1080, 1920)), text, size=80).save(png)
            inputs += ["-i", str(png)]
            graph.append(f"[{last}][{i + 1}:v]overlay=enable='between(t,{a:.2f},{b:.2f})'[v{i}]")
            last = f"v{i}"
        # Video-ul se buclează dacă e mai scurt decât audio-ul.
        ffmpeg("-stream_loop", "-1", "-ss", f"{video_start:.3f}", "-i", str(video), "-i", str(audio), *inputs,
               "-filter_complex", ";".join(graph), "-map", f"[{last}]", "-map", "1:a",
               "-t", f"{length:.3f}", *ENCODE, "-crf", "21", "-c:a", "aac", "-b:a", "192k", str(dst))


if __name__ == "__main__":
    t = float(sys.argv[5]) if len(sys.argv) > 5 else 0.0
    bars = detect_bars(sys.argv[1], t)
    make_ugc(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], t, t, bars, find_framing(sys.argv[1], t, 15, bars))
