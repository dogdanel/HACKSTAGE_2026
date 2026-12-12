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


def analyze(y, sr, with_repeat=True):
    """Semnalele normalizate 0..1 pe cadru + bătăile. Separat de alegere ca să le refolosească calibrate.py."""
    rms = librosa.feature.rms(y=y, hop_length=HOP)[0]
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP)
    n = min(len(rms), len(onset))
    tempo, beats = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=HOP)
    # Prima bătaie a măsurii = faza (0..3) cu cele mai puternice atacuri în bas (kick-ul cade pe 1).
    bass = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP, fmax=200, n_mels=8)
    phase = int(np.argmax([bass[beats[p::BEATS_PER_BAR]].mean() for p in range(BEATS_PER_BAR)])) if len(beats) else 0
    beat_t = librosa.frames_to_time(beats, sr=sr, hop_length=HOP)
    norm = lambda a: a[:n] / (a.max() + 1e-9)
    return {
        "energy": norm(rms), "onset": norm(onset),
        "repeat": norm(repetition(y, sr, n)) if with_repeat else None,
        "tempo": float(np.atleast_1d(tempo)[0]), "beats": beat_t,
        "downbeats": beat_t[phase::BEATS_PER_BAR], "duration": len(y) / sr,
    }


def pick_starts(a, length=HOOK_SEC, n=1, weights=None, start=None):
    """Primele n ferestre care nu se suprapun, cele mai bune întâi (sau start-ul dat manual ca prima),
    fiecare aliniată pe prima bătaie a măsurii."""
    w_e, w_o, w_r = weights or (W_ENERGY, W_ONSET, W_REPEAT)
    size, dur = a["energy"].size, max(a["duration"], 1e-9)
    win = int(length * size / dur)
    if size <= win or len(a["beats"]) < BEATS_PER_BAR:
        return [min(start or 0.0, max(dur - length, 0.0))]
    score = w_e * a["energy"] + w_o * a["onset"] + (w_r * a["repeat"] if w_r and a["repeat"] is not None else 0)
    csum = np.concatenate([[0.0], np.cumsum(score)])
    windows = csum[win:] - csum[:-win]
    raw = []
    for k in range(n):
        if k == 0 and start is not None:
            i = min(int(start * size / dur), len(windows) - 1)
        elif np.isfinite(windows).any():
            i = int(np.argmax(windows))
        else:
            break  # piesa e prea scurtă pentru încă o fereastră fără suprapunere
        raw.append(i * dur / size)
        windows[max(0, i - win + 1): i + win] = -np.inf  # nicio fereastră care o atinge pe asta
    downbeats = a["downbeats"][a["downbeats"] <= dur - length]
    bar = BEATS_PER_BAR * 60 / max(a["tempo"], 1e-9)
    snapped = []
    for t in raw:
        near = downbeats[np.abs(downbeats - t) <= bar] if len(downbeats) else downbeats
        # Fără bătaie găsită în apropiere (intro liniștit), nu mutăm tăietura departe de unde a ales-o scorul.
        snapped.append(float(near[np.argmin(np.abs(near - t))]) if len(near) else t)
    return snapped


def pick_start(a, length=HOOK_SEC, weights=None, start=None):
    """Fereastra cu scorul maxim (sau start-ul dat manual), aliniată pe prima bătaie a măsurii."""
    return pick_starts(a, length, 1, weights, start)[0]


def find_hook(y, sr, length=HOOK_SEC, start=None):
    """Returnează (start_sec, tempo_bpm, beat_times). y e mono. start dat manual = doar îl aliniem pe bătaie."""
    a = analyze(y, sr, with_repeat=start is None and W_REPEAT > 0)
    return pick_start(a, length, start=start), a["tempo"], a["beats"]


def cut_hooks(src, dsts, length=HOOK_SEC, start=None, weights=None):
    """Scrie len(dsts) momente din piesă, fără suprapunere: dsts[0] = hook-ul principal, restul = alte momente bune.
    weights = (energie, lovituri, repetare), ex. din genuri.json; implicit W_*.
    Returnează [{start, length, tempo}] în aceeași ordine (pot fi mai puține dacă piesa e scurtă)."""
    w_repeat = (weights or (W_ENERGY, W_ONSET, W_REPEAT))[2]
    y, sr = librosa.load(src, sr=None, mono=False)
    a = analyze(librosa.to_mono(y), sr, with_repeat=w_repeat > 0 and (start is None or len(dsts) > 1))
    out = []
    for dst, t in zip(dsts, pick_starts(a, length, len(dsts), weights, start)):
        i, j = int(t * sr), int((t + length) * sr)
        clip = y[..., i:j].copy()
        fade = int(0.03 * sr)  # 30 ms ca să nu pocnească la tăietură
        clip[..., :fade] *= np.linspace(0, 1, fade)
        clip[..., -fade:] *= np.linspace(1, 0, fade)
        sf.write(dst, clip.T, sr)
        out.append({"start": round(t, 3), "length": length, "tempo": round(a["tempo"], 1)})
    return out


def cut_hook(src, dst, length=HOOK_SEC, start=None):
    return cut_hooks(src, [dst], length, start)[0]


if __name__ == "__main__":
    print(json.dumps(cut_hook(sys.argv[1], sys.argv[2])))
