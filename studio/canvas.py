"""Etapa 3a: Spotify Canvas (9:16, 8 s, buclă fără cusătură). Uz: python canvas.py video.mp4 canvas.mp4 [start_sec]"""
import os
import re
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
import numpy as np

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
CANVAS_SEC, XFADE_SEC = 8.0, 0.75
# Mărirea la 1080x1920 e de ~2x pe clipurile late: Lanczos + sharpen blând ca să nu iasă moale.
CROP_9_16 = "crop=w=min(iw\\,ih*9/16):h=min(ih\\,iw*16/9)"
UPSCALE = "scale=1080:1920:flags=lanczos,unsharp=5:5:0.6:5:5:0,setsar=1,fps=30"
FACE_MODEL = Path(__file__).parent / "models" / "face_detection_yunet_2023mar.onnx"  # YuNet, opencv_zoo (MIT)
# Fire per codare: x264 ia implicit ~1,5 fire pe procesor. Pe un server cu 48 de procesoare, cele 5-7 clipuri randate
# in paralel depasesc limita de 1000 de procese a containerului (Railway) si encoderul nu porneste. 4 fire ajung la 1080p.
THREADS = os.environ.get("STUDIO_FFMPEG_THREADS", "4")
ENCODE = ["-c:v", "libx264", "-threads", THREADS, "-preset", "veryfast", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]


def vertical(bars=None, framing=None):
    """Filtrul 9:16. bars = 'w:h:x:y' de la detect_bars (scoate barele negre/albe);
    framing = [(t0, t1, x0, x1), ...] de la find_framing: centrul crop-ului (0..1) merge liniar de la x0 la x1."""
    crop = CROP_9_16
    if framing:
        terms = []
        for i, (t0, t1, x0, x1) in enumerate(framing):
            last = i == len(framing) - 1
            when = f"gte(t\\,{t0:.3f})" + ("" if last else f"*lt(t\\,{t1:.3f})")
            slope = (x1 - x0) / (t1 - t0) if t1 > t0 else 0.0
            value = f"{x0:.4f}" if abs(slope) < 1e-6 else f"({x0:.4f}+{slope:.4f}*(t-{t0:.3f}))"
            terms.append(f"{when}*{value}")
        crop += f":x=min(max(iw*({'+'.join(terms)})-ow/2\\,0)\\,iw-ow)"
    return ",".join(([f"crop={bars}"] if bars else []) + [crop, UPSCALE])


def frame_size(src, bars=None):
    if bars:
        return tuple(map(int, bars.split(":")[:2]))
    frames = imageio_ffmpeg.read_frames(str(src))
    size = next(frames)["size"]
    frames.close()
    return size


def face_samples(src, start, seconds, bars=None, fps=4, height=540):
    """[(t, [(x_centru 0..1, mărime), ...])] la `fps` cadre/s: toate fețele clare din fiecare cadru."""
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")  # altfel OpenCV 5 afișează un avertisment inofensiv
    import cv2  # import local: doar partea asta are nevoie de OpenCV

    w, h = frame_size(src, bars)
    fw = round(height * w / h / 2) * 2
    vf = ",".join(([f"crop={bars}"] if bars else []) + [f"fps={fps}", f"scale={fw}:{height}", "format=bgr24"])
    raw = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}", "-t", str(seconds),
                          "-i", str(src), "-vf", vf, "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    size = fw * height * 3
    imgs = np.frombuffer(raw, np.uint8)[: len(raw) // size * size].reshape(-1, height, fw, 3)
    detector = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (fw, height), score_threshold=0.6)
    out = []
    for i, img in enumerate(imgs):
        _, faces = detector.detect(np.ascontiguousarray(img))
        # Fețe de minim ~5% din înălțime: prinde și planurile largi, ignoră fețe mici din fundal/postere.
        faces = [] if faces is None else [f for f in faces if f[3] >= 0.05 * height]
        out.append((i / fps, [(float((f[0] + f[2] / 2) / fw), float(f[2] * f[3])) for f in faces]))
    return out


def scene_cuts(src, start, seconds, threshold=0.3, min_shot=0.5):
    """Momentele (sec, relativ la start) în care se schimbă cadrul (shot) în clip."""
    err = subprocess.run([FFMPEG, "-hide_banner", "-ss", f"{start:.3f}", "-t", str(seconds), "-i", str(src),
                          "-vf", f"scale=320:-2,select='gt(scene\\,{threshold})',showinfo", "-an", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    cuts = []
    for t in map(float, re.findall(r"pts_time:([\d.]+)", err)):
        if t >= min_shot and (not cuts or t - cuts[-1] >= min_shot):  # flash-urile scurte nu sunt shot-uri noi
            cuts.append(t)
    return cuts


def busiest_x(xs):
    """Zona (10% din lățime) unde apare cel mai des fața; cu doi oameni, media ar cădea între ei."""
    xs = np.array(xs)
    bins = np.clip((xs * 10).astype(int), 0, 9)
    return float(xs[bins == np.bincount(bins, minlength=10).argmax()].mean())


def find_framing(src, start=0.0, seconds=15, bars=None):
    """Traiectoria crop-ului: [(t0, t1, x0, x1)] sau None dacă artistul nu apare deloc clar.
    Pe fiecare shot, fața e urmărită cu filtru Kalman + netezire (tracking.py); la tăieturi, crop-ul sare odată cu ele."""
    from tracking import camera_path, smooth_track

    samples = face_samples(src, start, seconds, bars)
    largest = lambda faces: max(faces, key=lambda f: f[1])[0]
    seen = [largest(faces) for _, faces in samples if faces]
    if len(seen) < 0.15 * len(samples):
        return None
    fallback = busiest_x(seen)  # pentru shot-urile fără față (artist cu spatele, planuri de detaliu)
    bounds = [0.0, *scene_cuts(src, start, seconds), float(seconds)]
    framing = []
    for a, b in zip(bounds, bounds[1:]):
        shot = [(t, faces) for t, faces in samples if a <= t < b]
        biggest = [largest(faces) for _, faces in shot if faces]
        if not biggest:
            framing.append((a, b, fallback, fallback))
            continue
        # Pornim de la unde apare cel mai des cea mai mare față din shot (artistul, nu figuranții).
        xs = camera_path(smooth_track([t for t, _ in shot], [[x for x, _ in faces] for _, faces in shot], busiest_x(biggest)))
        ts = [t for t, _ in shot]
        framing.append((a, ts[0], xs[0], xs[0]))
        framing += [(ts[i], ts[i + 1], xs[i], xs[i + 1]) for i in range(len(ts) - 1)]
        framing.append((ts[-1], b, xs[-1], xs[-1]))
    return [seg for seg in framing if seg[1] > seg[0]]


def detect_bars(src, start=0.0, seconds=10):
    """Barele arse în imagine (negre la clipurile cinematice, uneori albe) -> 'w:h:x:y' de păstrat, sau None."""
    best = None
    for prefix in ("", "negate,"):  # negate: barele albe devin negre și le prinde același cropdetect
        err = subprocess.run([FFMPEG, "-hide_banner", "-ss", f"{start:.3f}", "-t", str(seconds), "-i", str(src),
                              "-vf", f"{prefix}cropdetect=limit=24:round=2:reset=0", "-an", "-f", "null", "-"],
                             capture_output=True, text=True).stderr
        found = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", err)
        size = re.search(r"Video: .*?(\d{2,5})x(\d{2,5})", err)
        if not found or not size:
            continue
        w, h, x, y = map(int, found[-1])
        W, H = map(int, size.groups())
        if w * h < 0.5 * W * H:  # ar tăia peste jumătate: probabil scenă întunecată/albă, nu bare
            continue
        if w >= 0.98 * W and h >= 0.98 * H:  # bare neglijabile
            continue
        if best is None or w * h < best[0] * best[1]:
            best = (w, h, x, y)
    return ":".join(map(str, best)) if best else None


def ffmpeg(*args):
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-filter_threads", "2", *args], check=True)


def video_duration(path):
    frames = imageio_ffmpeg.read_frames(str(path))  # citește doar antetul, nu decodează tot clipul
    meta = next(frames)
    frames.close()
    return meta["duration"]


def make_canvas(src, dst, start=0.0, bars=None, framing=None):
    need = CANVAS_SEC + XFADE_SEC
    dur = video_duration(src)
    if dur < need:
        raise ValueError(f"{src}: are {dur:.1f}s, Canvas-ul cere minim {need:.1f}s")
    start = min(start, dur - need)
    # Segment de 8.75s: partea [0.75, 8.75] e clipul; ultimele 0.75s se topesc în [0, 0.75],
    # deci ultimul cadru == primul cadru și bucla se leagă invizibil.
    graph = (
        f"[0:v]{vertical(bars, framing)},split[a][b];"
        f"[a]trim={XFADE_SEC}:{need},setpts=PTS-STARTPTS[main];"
        f"[b]trim=0:{XFADE_SEC},setpts=PTS-STARTPTS[head];"
        f"[main][head]xfade=transition=fade:duration={XFADE_SEC}:offset={CANVAS_SEC - XFADE_SEC},format=yuv420p[v]"
    )
    ffmpeg("-ss", f"{start:.3f}", "-t", f"{need:.3f}", "-i", str(src), "-filter_complex", graph,
           "-map", "[v]", "-an", *ENCODE, "-crf", "20", str(dst))


if __name__ == "__main__":
    t = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
    bars = detect_bars(sys.argv[1], t)
    make_canvas(sys.argv[1], sys.argv[2], t, bars, find_framing(sys.argv[1], t, CANVAS_SEC + XFADE_SEC, bars))
