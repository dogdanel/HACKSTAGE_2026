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
ENCODE = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]


def vertical(bars=None, face_x=None):
    """Filtrul 9:16. bars = 'w:h:x:y' de la detect_bars (scoate barele negre);
    face_x = 0..1 de la find_face_x (centrează crop-ul pe artist în loc de mijlocul cadrului)."""
    crop = CROP_9_16
    if face_x is not None:
        crop += f":x=min(max(iw*{face_x:.3f}-ow/2\\,0)\\,iw-ow)"
    return ",".join(([f"crop={bars}"] if bars else []) + [crop, UPSCALE])


def find_face_x(src, start=0.0, seconds=15, bars=None, samples=12):
    """Poziția orizontală (0..1) a feței principale în segment, sau None dacă nu apare destul de des.
    shortcut: crop fix pe tot clipul; dacă artistul traversează cadrul, ar trebui crop care urmărește fața."""
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")  # altfel OpenCV 5 afișează un avertisment inofensiv
    import cv2  # import local: doar partea asta are nevoie de OpenCV

    if bars:
        w, h = map(int, bars.split(":")[:2])
    else:
        frames = imageio_ffmpeg.read_frames(str(src))
        w, h = next(frames)["size"]
        frames.close()
    fh = 360
    fw = round(fh * w / h / 2) * 2
    vf = ",".join(([f"crop={bars}"] if bars else []) + [f"fps={samples / seconds}", f"scale={fw}:{fh}", "format=bgr24"])
    raw = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}", "-t", str(seconds),
                          "-i", str(src), "-vf", vf, "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    size = fw * fh * 3
    imgs = np.frombuffer(raw, np.uint8)[: len(raw) // size * size].reshape(-1, fh, fw, 3)
    detector = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (fw, fh), score_threshold=0.7)
    centers = []
    for img in imgs:
        _, faces = detector.detect(np.ascontiguousarray(img))
        if faces is not None and len(faces):
            x, _, fw_, _ = max(faces, key=lambda f: f[2] * f[3])[:4]  # cea mai mare față = artistul
            centers.append((x + fw_ / 2) / fw)
    if len(imgs) == 0 or len(centers) < 0.25 * len(imgs):
        return None
    # Cu doi oameni în cadru, media/mediana ar cădea între ei: luăm zona (10% din lățime) cu cele mai multe apariții.
    bins = np.clip((np.array(centers) * 10).astype(int), 0, 9)
    top = np.bincount(bins, minlength=10).argmax()
    return float(np.mean(np.array(centers)[bins == top]))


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
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def video_duration(path):
    frames = imageio_ffmpeg.read_frames(str(path))  # citește doar antetul, nu decodează tot clipul
    meta = next(frames)
    frames.close()
    return meta["duration"]


def make_canvas(src, dst, start=0.0, bars=None, face_x=None):
    need = CANVAS_SEC + XFADE_SEC
    dur = video_duration(src)
    if dur < need:
        raise ValueError(f"{src}: are {dur:.1f}s, Canvas-ul cere minim {need:.1f}s")
    start = min(start, dur - need)
    # Segment de 8.75s: partea [0.75, 8.75] e clipul; ultimele 0.75s se topesc în [0, 0.75],
    # deci ultimul cadru == primul cadru și bucla se leagă invizibil.
    graph = (
        f"[0:v]{vertical(bars, face_x)},split[a][b];"
        f"[a]trim={XFADE_SEC}:{need},setpts=PTS-STARTPTS[main];"
        f"[b]trim=0:{XFADE_SEC},setpts=PTS-STARTPTS[head];"
        f"[main][head]xfade=transition=fade:duration={XFADE_SEC}:offset={CANVAS_SEC - XFADE_SEC},format=yuv420p[v]"
    )
    ffmpeg("-ss", f"{start:.3f}", "-t", f"{need:.3f}", "-i", str(src), "-filter_complex", graph,
           "-map", "[v]", "-an", *ENCODE, "-crf", "20", str(dst))


if __name__ == "__main__":
    t = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
    bars = detect_bars(sys.argv[1], t)
    make_canvas(sys.argv[1], sys.argv[2], t, bars, find_face_x(sys.argv[1], t, CANVAS_SEC, bars))
