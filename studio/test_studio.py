"""Self-check pe date sintetice: python test_studio.py. Piesă de 60s la 120 BPM cu "refren" tare între 30-45s."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import soundfile as sf
from PIL import Image

from canvas import FFMPEG, detect_bars, find_framing, make_canvas, vertical
from carousel import best_lines
from tracking import camera_path, smooth_track
from hook import cut_hook
import run
import teaser

SR = 22050


def synth_song(path):
    y = np.zeros(60 * SR)
    rng = np.random.default_rng(1)
    kick = np.sin(2 * np.pi * 60 * np.arange(int(0.15 * SR)) / SR) * np.exp(-np.arange(int(0.15 * SR)) / 800)
    for i in range(120):  # 120 bătăi = 60s la 120 BPM
        t = i * 0.5
        loud = 30 <= t < 45
        amp = (1.0 if loud else 0.25) * (1.0 if i % 4 == 0 else 0.6)  # accent pe prima bătaie
        s = int(t * SR)
        y[s:s + len(kick)] += amp * kick
        if loud:  # hi-hat pe optimi doar în refren
            for off in (0, 0.25):
                h = int((t + off) * SR)
                y[h:h + 800] += 0.3 * rng.standard_normal(800) * np.exp(-np.arange(800) / 150)
    sf.write(path, np.stack([y, y]).T * 0.8, SR)


def check_tracking():
    rng = np.random.default_rng(0)
    t = np.arange(0, 8, 0.25)
    truth = 0.3 + 0.05 * t  # artistul traversează încet cadrul
    noisy = truth + rng.normal(0, 0.03, len(t))
    cands = [[z] for z in noisy]
    cands[10] = []  # cadru fără față detectată
    cands[20] = [0.95]  # detecție greșită / altă persoană departe
    cands[25] = [float(noisy[25]), 0.9]  # doi oameni: trebuie ales cel de pe traiectorie
    est = smooth_track(list(t), cands, float(noisy[0]))
    ratios = []
    for seed in range(20):  # media pe mai multe rulări, ca testul să nu depindă de un zgomot norocos
        r = np.random.default_rng(seed)
        z = truth + r.normal(0, 0.03, len(t))
        ratios.append(np.abs(smooth_track(list(t), [[v] for v in z], float(z[0])) - truth).mean() / np.abs(z - truth).mean())
    assert np.mean(ratios) < 0.6, np.mean(ratios)  # cel puțin 40% mai precis decât detectorul brut
    assert abs(est[20] - truth[20]) < 0.05 and abs(est[25] - truth[25]) < 0.05  # outlier și a doua față ignorate
    assert np.abs(np.diff(est, 2)).max() < np.abs(np.diff(noisy, 2)).max() / 3  # mișcare lină, fără tremur
    # operatorul: artist pe loc -> crop fix; artist care traversează -> crop-ul îl urmează fără să-l piardă din cadru
    still = smooth_track(list(t), [[0.5 + v] for v in rng.normal(0, 0.03, len(t))], 0.5)
    assert np.ptp(camera_path(still)) < 0.005, np.ptp(camera_path(still))
    cam = camera_path(est)
    assert np.abs(cam - truth).max() < 0.08 and np.abs(np.diff(cam, 2)).max() <= np.abs(np.diff(est, 2)).max() + 1e-9


def main():
    with tempfile.TemporaryDirectory() as tmp:
        inp, out = Path(tmp, "input"), Path(tmp, "output")
        inp.mkdir()
        synth_song(inp / "piesa.wav")

        info = cut_hook(inp / "piesa.wav", Path(tmp, "h.wav"))
        assert abs(info["start"] - 30) < 1.0, info
        assert min(info["start"] % 2.0, 2.0 - info["start"] % 2.0) < 0.1, f"nu e pe prima bătaie: {info}"

        # greutățile: fiecare gen din genuri.json se citește, iar valorile proaste sunt refuzate
        for gen in json.loads((Path(run.__file__).parent / "genuri.json").read_text(encoding="utf-8")):
            assert len(run.weights(gen)) == 3 and sum(run.weights(gen)) > 0, gen
        assert run.weights("0.4,0.2,0.4") == (0.4, 0.2, 0.4)
        for bad in ["0,0,0", "1,2", "2,0,0", "-1,1,1", "jazz"]:
            try:
                run.weights(bad)
                raise AssertionError(f"ar fi trebuit refuzat: {bad}")
            except (run.argparse.ArgumentTypeError, ValueError):
                pass

        check_tracking()
        assert "refren x" in best_lines(["a", "refren x", "b", "refren x", "c"], 2)

        clean = Path(tmp, "clean.mp4")
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30",
                        "-t", "12", str(clean)], check=True)
        assert detect_bars(clean) is None
        assert find_framing(clean, 0, 10) is None  # testsrc nu are fețe
        # Crop care sare stânga -> dreapta între shot-uri: cadrul de la 4s trebuie să difere de cel de la 0s.
        make_canvas(clean, Path(tmp, "framing.mp4"), 0, None, [(0.0, 3.0, 0.0, 0.0), (3.0, 6.0, 1.0, 1.0), (6.0, 12.0, 0.5, 0.5)])
        frames = imageio_ffmpeg.read_frames(str(Path(tmp, "framing.mp4")))
        next(frames)
        grab = lambda: np.frombuffer(next(frames), np.uint8).reshape(1920, 1080, 3).astype(int)
        first = grab()
        for _ in range(30 * 4 - 2):
            next(frames)
        later = grab()
        frames.close()
        assert np.abs(first - later).mean() > 60, "crop-ul nu s-a mutat între shot-uri"  # fix: ~22, mutat: ~117
        # Clip "cinematic": imagine 1280x544 cu bare negre arse sus/jos (88 px).
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc=size=1280x544:rate=30,pad=1280:720:0:88:black", "-t", "20", str(inp / "clip.mp4")],
                       check=True)
        assert detect_bars(inp / "clip.mp4") == "1280:544:0:88", detect_bars(inp / "clip.mp4")
        Image.new("RGB", (800, 800), "tomato").save(inp / "coperta.jpg")
        (inp / "versuri.lrc").write_text("[00:10.00]vers din strofă\n[00:30.00]asta e refrenul\n"
                                         "[00:34.00]îl cânți și tu\n[00:38.00]asta e refrenul\n[00:42.00]final\n")
        run.main(inp, out)  # fără postari.txt -> sare peste LLM

        res = out / "piesa"
        info = json.loads((res / "hook.json").read_text())
        starts = sorted(h["start"] for h in info["momente"])
        assert len(starts) == 3 and all(b - a >= 14 for a, b in zip(starts, starts[1:])), starts  # fără suprapunere
        for name in ["hook.wav", "hook_sped_up.wav", "hook_slowed_reverb.wav", "canvas.mp4", "ugc.mp4", "slide_1.jpg",
                     "hook_2.wav", "ugc_2.mp4", "hook_3.wav", "ugc_3.mp4", "teaser_base.mp4", "endcard_bg.jpg", "endcard.json"]:
            assert (res / name).exists(), name
        assert abs(sf.info(res / "hook_sped_up.wav").duration - 15 / 1.13) < 0.1
        assert np.abs(sf.read(res / "hook_slowed_reverb.wav")[0]).max() <= 0.9
        assert abs(imageio_ffmpeg.count_frames_and_secs(str(res / "canvas.mp4"))[1] - 8) < 0.1
        # teaser: hook + 3 s de cartonaș; cartonașul (pătrat roșu) apare doar la final, iar alt PNG e refuzat
        assert abs(imageio_ffmpeg.count_frames_and_secs(str(res / "teaser_base.mp4"))[1] - 18) < 0.2
        card = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        card.paste((255, 0, 0, 255), (100, 100, 500, 500))
        card.save(res / "card.png")
        teaser.export_teaser(res, res / "card.png")
        tf = [np.frombuffer(x, np.uint8).reshape(1920, 1080, 3) for x in list(imageio_ffmpeg.read_frames(str(res / "teaser.mp4")))[1:]]
        assert tf[-5][300, 300, 0] > 200 and tf[-5][300, 300, 1] < 60 and tf[150][300, 300, 1] > 60, "cartonașul lipsește sau apare prea devreme"
        Image.new("RGBA", (500, 500)).save(res / "rau.png")
        try:
            teaser.export_teaser(res, res / "rau.png")
            raise AssertionError("PNG-ul de altă mărime trebuia refuzat")
        except ValueError:
            pass
        assert abs(imageio_ffmpeg.count_frames_and_secs(str(res / "ugc.mp4"))[1] - 15) < 0.2
        for name in ["canvas.mp4", "ugc.mp4"]:
            frames = imageio_ffmpeg.read_frames(str(res / name))
            meta = next(frames)
            assert meta["size"] == (1080, 1920), meta["size"]
            img = np.frombuffer(next(frames), np.uint8).reshape(1920, 1080, 3)
            frames.close()
            assert img[:40].mean() > 20 and img[-40:].mean() > 20, f"{name}: bare negre sus/jos"
    print("OK")


if __name__ == "__main__":
    sys.exit(main())
