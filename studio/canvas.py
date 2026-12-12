"""Etapa 3a: Spotify Canvas (9:16, 8 s, buclă fără cusătură). Uz: python canvas.py video.mp4 canvas.mp4 [start_sec]"""
import subprocess
import sys

import imageio_ffmpeg

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
CANVAS_SEC, XFADE_SEC = 8.0, 0.75
VERTICAL = "crop=w=min(iw\\,ih*9/16):h=min(ih\\,iw*16/9),scale=1080:1920,setsar=1,fps=30"


def ffmpeg(*args):
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def video_duration(path):
    frames = imageio_ffmpeg.read_frames(str(path))  # citește doar antetul, nu decodează tot clipul
    meta = next(frames)
    frames.close()
    return meta["duration"]


def make_canvas(src, dst, start=0.0):
    need = CANVAS_SEC + XFADE_SEC
    dur = video_duration(src)
    if dur < need:
        raise ValueError(f"{src}: are {dur:.1f}s, Canvas-ul cere minim {need:.1f}s")
    start = min(start, dur - need)
    # Segment de 8.75s: partea [0.75, 8.75] e clipul; ultimele 0.75s se topesc în [0, 0.75],
    # deci ultimul cadru == primul cadru și bucla se leagă invizibil.
    graph = (
        f"[0:v]{VERTICAL},split[a][b];"
        f"[a]trim={XFADE_SEC}:{need},setpts=PTS-STARTPTS[main];"
        f"[b]trim=0:{XFADE_SEC},setpts=PTS-STARTPTS[head];"
        f"[main][head]xfade=transition=fade:duration={XFADE_SEC}:offset={CANVAS_SEC - XFADE_SEC},format=yuv420p[v]"
    )
    ffmpeg("-ss", f"{start:.3f}", "-t", f"{need:.3f}", "-i", str(src), "-filter_complex", graph,
           "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(dst))


if __name__ == "__main__":
    make_canvas(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 0.0)
