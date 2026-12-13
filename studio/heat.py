"""Zonele fierbinti din audio, cand YouTube nu da "Cele mai redate": aceeasi formula ca hook-ul din Studio
(energie, lovituri, repetare), pe toata piesa, plus fereastra cea mai buna.
Uz: python heat.py piesa.wav  -> JSON pe stdout: {"duration", "heatmap": [[start, end, 0..1], ...], "hook": [start, end]}"""
import json
import sys

import librosa
import numpy as np

from hook import W_ENERGY, W_ONSET, W_REPEAT, analyze, pick_starts

BINS = 100          # cate bucati are curba (cat "Cele mai redate" de pe YouTube)
HOOK_LEN = 10.0     # cat tine zona marcata, ca in pagina: un hook de clip scurt
SR = 22050


def heat(y, sr):
    a = analyze(y, sr)
    score = W_ENERGY * a["energy"] + W_ONSET * a["onset"] + W_REPEAT * a["repeat"]
    dur, n = a["duration"], score.size
    edges = np.linspace(0, n, BINS + 1).astype(int)
    vals = np.array([score[edges[i]:max(edges[i + 1], edges[i] + 1)].mean() for i in range(BINS)])
    vals = vals / (vals.max() + 1e-9)
    step = dur / BINS
    start = pick_starts(a, min(HOOK_LEN, dur))[0]
    return {"duration": round(dur, 2),
            "heatmap": [[round(i * step, 2), round((i + 1) * step, 2), round(float(v), 3)] for i, v in enumerate(vals)],
            "hook": [round(start, 2), round(min(start + HOOK_LEN, dur), 2)], "tempo": round(a["tempo"])}


if __name__ == "__main__":
    y, sr = librosa.load(sys.argv[1], sr=SR, mono=True)
    print(json.dumps(heat(y, sr)))
