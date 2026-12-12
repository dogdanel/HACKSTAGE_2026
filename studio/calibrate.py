"""Calibrează greutățile detectorului de hook pe piese unde știi unde e refrenul.
Scrie în studio/refrene.txt câte o linie:   bucată din numele fișierului | m:ss
    Filipineza | 0:52
    Viata exclusivista | 1:01
Piesele se caută în input/ și input/vechi/. Apoi: python calibrate.py"""
import itertools
import sys
from pathlib import Path

import librosa
import numpy as np

import hook
from run import KINDS, seconds

HERE = Path(__file__).parent
TOLERANCE = 3.0  # secunde: cât poate greși start-ul ca să conteze drept "a prins refrenul"


def load_labels(path):
    audio = [p for d in (HERE / "input", HERE / "input" / "vechi") if d.exists()
             for p in d.iterdir() if p.suffix.lower() in KINDS["audio"]]
    labels = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if "|" not in line or line.strip().startswith("#"):
            continue
        name, t = (x.strip() for x in line.split("|", 1))
        match = [p for p in audio if name.lower() in p.name.lower()]
        if len(match) != 1:
            sys.exit(f"'{name}': găsesc {len(match)} fișiere audio care se potrivesc, vreau exact unul")
        labels.append((match[0], seconds(t)))
    if not labels:
        sys.exit(f"{path.name} nu are nicio linie 'nume | m:ss'")
    return labels


def evaluate(analyses, weights):
    errors = [abs(hook.pick_start(a, weights=weights) - truth) for a, truth in analyses]
    return sum(e <= TOLERANCE for e in errors), float(np.mean(errors)), errors


def main(labels_path=HERE / "refrene.txt"):
    labels = load_labels(Path(labels_path))
    analyses = []
    for path, truth in labels:
        y, sr = librosa.load(path, sr=None)
        analyses.append((hook.analyze(y, sr), truth))
        print(f"analizat: {path.name[:60]}")

    steps = np.round(np.arange(0, 1.01, 0.1), 1)
    grid = [(float(e), float(o), round(1 - float(e) - float(o), 1)) for e, o in itertools.product(steps, steps) if e + o <= 1.0001]
    # Cele mai multe refrene prinse; la egalitate, eroarea medie cea mai mică.
    ranked = sorted(grid, key=lambda w: (-evaluate(analyses, w)[0], evaluate(analyses, w)[1]))

    current = (hook.W_ENERGY, hook.W_ONSET, hook.W_REPEAT)
    for name, w in [("acum", current), ("cel mai bun", ranked[0])]:
        hits, mean_err, errors = evaluate(analyses, w)
        print(f"\n{name}: W_ENERGY, W_ONSET, W_REPEAT = {w} -> {hits}/{len(labels)} refrene prinse, eroare medie {mean_err:.1f}s")
        for (path, truth), (a, _), err in zip(labels, analyses, errors):
            got = hook.pick_start(a, weights=w)
            print(f"   {'✓' if err <= TOLERANCE else '✗'} {path.stem[:45]:45}  refren {truth:6.1f}s  ales {got:6.1f}s")
    print(f"\nPune în hook.py:  W_ENERGY, W_ONSET, W_REPEAT = {ranked[0][0]}, {ranked[0][1]}, {ranked[0][2]}")


if __name__ == "__main__":
    main(*sys.argv[1:])
