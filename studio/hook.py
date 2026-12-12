"""Etapa 2a: detectorul de hook. Uz: python hook.py piesa.mp3 hook.wav"""
import json
import sys

import librosa
import numpy as np
import soundfile as sf

HOOK_SEC = 15.0
HOP = 512
# Pragurile de calibrat "cu urechea" (suma = 1): volum, densitatea loviturilor și cât de des
# revine partea respectivă în piesă (refrenul se repetă; asta îl face "catchy").
W_ENERGY, W_ONSET, W_REPEAT = 0.6, 0.2, 0.2
BEATS_PER_BAR = 4  # shortcut: presupune 4/4; pentru 3/4 sau 6/8 schimbă aici


def repetition(y, sr, n):
    """Pe cadru: cât de mult seamănă momentul ăsta (melodie + armonie pe ~1.5s) cu alte locuri din piesă."""
    hop = HOP * 8  # rezoluție mai mică: matricea de asemănare e pătratică în numărul de cadre
    chroma = librosa.feature.chroma_stft(y=y, sr=sr, hop_length=hop)
    seq = librosa.feature.stack_memory(chroma, n_steps=int(1.5 * sr / hop))
    # width: ignoră vecinii apropiați (~4s), altfel orice moment "se repetă" cu el însuși
    rec = librosa.segment.recurrence_matrix(seq, mode="affinity", sym=True, width=int(4 * sr / hop))
    rep = np.asarray(rec.sum(axis=0)).ravel()
    return np.interp(np.arange(n), np.arange(len(rep)) * 8, rep)


def find_hook(y, sr, length=HOOK_SEC, start=None):
    """Returnează (start_sec, tempo_bpm, beat_times). y e mono. start dat manual = doar îl aliniem pe bătaie."""
    rms = librosa.feature.rms(y=y, hop_length=HOP)[0]
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP)
    n = min(len(rms), len(onset))
    win = int(length * sr / HOP)
    tempo, beats = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=HOP)
    tempo = float(np.atleast_1d(tempo)[0])
    beat_t = librosa.frames_to_time(beats, sr=sr, hop_length=HOP)
    if n <= win or len(beats) < BEATS_PER_BAR:
        return min(start or 0.0, max(len(y) / sr - length, 0.0)), tempo, beat_t

    if start is None:
        rep = repetition(y, sr, n)
        score = (W_ENERGY * rms[:n] / (rms.max() + 1e-9) + W_ONSET * onset[:n] / (onset.max() + 1e-9)
                 + W_REPEAT * rep / (rep.max() + 1e-9))
        csum = np.concatenate([[0.0], np.cumsum(score)])
        start = int(np.argmax(csum[win:] - csum[:-win])) * HOP / sr

    # Prima bătaie a măsurii = faza (0..3) cu cele mai puternice atacuri în bas (kick-ul cade pe 1).
    bass = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP, fmax=200, n_mels=8)
    phase = int(np.argmax([bass[beats[p::BEATS_PER_BAR]].mean() for p in range(BEATS_PER_BAR)]))
    downbeats = beat_t[phase::BEATS_PER_BAR]
    downbeats = downbeats[downbeats <= len(y) / sr - length]
    if len(downbeats):
        start = float(downbeats[np.argmin(np.abs(downbeats - start))])
    return start, tempo, beat_t


def cut_hook(src, dst, length=HOOK_SEC, start=None):
    y, sr = librosa.load(src, sr=None, mono=False)
    start, tempo, _ = find_hook(librosa.to_mono(y), sr, length, start)
    a, b = int(start * sr), int((start + length) * sr)
    clip = y[..., a:b]
    fade = int(0.03 * sr)  # 30 ms ca să nu pocnească la tăietură
    clip = clip.copy()
    clip[..., :fade] *= np.linspace(0, 1, fade)
    clip[..., -fade:] *= np.linspace(1, 0, fade)
    sf.write(dst, clip.T, sr)
    return {"start": round(start, 3), "length": length, "tempo": round(tempo, 1)}


if __name__ == "__main__":
    print(json.dumps(cut_hook(sys.argv[1], sys.argv[2])))
