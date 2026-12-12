"""Etapa 2b: variante sped up / slowed + reverb. Uz: python variants.py hook.wav out_dir"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from scipy.signal import fftconvolve

SPEED_UP, SLOW_DOWN = 1.13, 0.87  # ±13%, în intervalul 12-15%
REVERB_SEC, REVERB_WET = 2.5, 0.35
PEAK = 10 ** (-1 / 20)  # -1 dBFS
LOUDNESS = "I=-14:TP=-1:LRA=11"  # -14 LUFS: nivelul la care TikTok/Spotify/YouTube aduc oricum piesele


def change_speed(y, sr, factor):
    # Resample = schimbare tip "bandă": tonul urcă/coboară odată cu viteza, ca variantele de pe TikTok.
    return librosa.resample(y, orig_sr=sr, target_sr=int(sr / factor))


def reverb(y, sr):
    rng = np.random.default_rng(0)
    t = np.arange(int(REVERB_SEC * sr)) / sr
    ir = rng.standard_normal(len(t)) * np.exp(-6.9 * t / REVERB_SEC)  # -60 dB la final
    ir /= np.sqrt((ir**2).sum())
    wet = fftconvolve(y, ir if y.ndim == 1 else ir[None, :], axes=-1)
    dry = np.pad(y, [(0, 0)] * (y.ndim - 1) + [(0, wet.shape[-1] - y.shape[-1])])
    return (1 - REVERB_WET) * dry + REVERB_WET * wet


def limit(y):
    y = np.tanh(1.5 * y / (np.abs(y).max() + 1e-9))  # compresie blândă a vârfurilor
    return y * PEAK / np.abs(y).max()


def normalize(path):
    """Aduce fișierul la -14 LUFS (2 treceri ffmpeg loudnorm, liniar = fără pompare), în loc."""
    from canvas import FFMPEG  # import local: canvas e partea video, variants rămâne folosibil singur

    err = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path), "-af", f"loudnorm={LOUDNESS}:print_format=json",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    m = json.loads(re.findall(r"\{[^{}]*\}", err)[-1])  # raportul JSON e ultimul bloc {...} din log
    measured = (f"measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
                f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    tmp = Path(path).with_suffix(".norm.wav")
    # Float ca să nu se taie nimic aici; limitatorul din loudnorm mai scapă vârfuri pe material foarte percutant.
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(path),
                    "-af", f"loudnorm={LOUDNESS}:{measured}", "-ar", str(sf.info(path).samplerate),
                    "-c:a", "pcm_f32le", str(tmp)], check=True)
    y, sr = sf.read(tmp)
    os.remove(tmp)
    peak = np.abs(y).max()
    sf.write(path, y * min(1.0, PEAK / peak) if peak else y, sr, subtype="PCM_16")  # plafon -1 dBFS garantat


def make_variants(src, out_dir):
    y, sr = librosa.load(src, sr=None, mono=False)
    out_dir, stem = Path(out_dir), Path(src).stem
    fast = out_dir / f"{stem}_sped_up.wav"
    slow = out_dir / f"{stem}_slowed_reverb.wav"
    sf.write(fast, limit(change_speed(y, sr, SPEED_UP)).T, sr)
    sf.write(slow, limit(reverb(change_speed(y, sr, SLOW_DOWN), sr)).T, sr)
    for p in (fast, slow):
        normalize(p)
    return fast, slow


if __name__ == "__main__":
    print(*make_variants(sys.argv[1], sys.argv[2]), sep="\n")
