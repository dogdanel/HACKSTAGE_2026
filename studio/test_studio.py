"""Self-check pe date sintetice: python test_studio.py. Piesă de 60s la 120 BPM cu "refren" tare între 30-45s."""
import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import soundfile as sf
from PIL import Image

from canvas import FFMPEG
from carousel import best_lines
from hook import cut_hook
import run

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


def main():
    with tempfile.TemporaryDirectory() as tmp:
        inp, out = Path(tmp, "input"), Path(tmp, "output")
        inp.mkdir()
        synth_song(inp / "piesa.wav")

        info = cut_hook(inp / "piesa.wav", Path(tmp, "h.wav"))
        assert abs(info["start"] - 30) < 1.0, info
        assert min(info["start"] % 2.0, 2.0 - info["start"] % 2.0) < 0.1, f"nu e pe prima bătaie: {info}"

        assert "refren x" in best_lines(["a", "refren x", "b", "refren x", "c"], 2)

        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30",
                        "-t", "20", str(inp / "clip.mp4")], check=True)
        Image.new("RGB", (800, 800), "tomato").save(inp / "coperta.jpg")
        (inp / "versuri.lrc").write_text("[00:10.00]vers din strofă\n[00:30.00]asta e refrenul\n"
                                         "[00:34.00]îl cânți și tu\n[00:38.00]asta e refrenul\n[00:42.00]final\n")
        run.main(inp, out)  # fără postari.txt -> sare peste LLM

        res = out / "piesa"
        for name in ["hook.wav", "hook_sped_up.wav", "hook_slowed_reverb.wav", "canvas.mp4", "ugc.mp4", "slide_1.jpg"]:
            assert (res / name).exists(), name
        assert abs(sf.info(res / "hook_sped_up.wav").duration - 15 / 1.13) < 0.1
        assert np.abs(sf.read(res / "hook_slowed_reverb.wav")[0]).max() <= 0.9
        assert abs(imageio_ffmpeg.count_frames_and_secs(str(res / "canvas.mp4"))[1] - 8) < 0.1
        assert abs(imageio_ffmpeg.count_frames_and_secs(str(res / "ugc.mp4"))[1] - 15) < 0.2
        meta = next(imageio_ffmpeg.read_frames(str(res / "canvas.mp4")))
        assert meta["size"] == (1080, 1920), meta["size"]
    print("OK")


if __name__ == "__main__":
    sys.exit(main())
