"""Etapa 2b: variante sped up / slowed + reverb. Uz: python variants.py hook.wav out_dir"""
import sys
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from scipy.signal import fftconvolve

SPEED_UP, SLOW_DOWN = 1.13, 0.87  # ±13%, în intervalul 12-15%
REVERB_SEC, REVERB_WET = 2.5, 0.35
PEAK = 10 ** (-1 / 20)  # -1 dBFS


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


def make_variants(src, out_dir):
    y, sr = librosa.load(src, sr=None, mono=False)
    out_dir, stem = Path(out_dir), Path(src).stem
    fast = out_dir / f"{stem}_sped_up.wav"
    slow = out_dir / f"{stem}_slowed_reverb.wav"
    sf.write(fast, limit(change_speed(y, sr, SPEED_UP)).T, sr)
    sf.write(slow, limit(reverb(change_speed(y, sr, SLOW_DOWN), sr)).T, sr)
    return fast, slow


if __name__ == "__main__":
    print(*make_variants(sys.argv[1], sys.argv[2]), sep="\n")
