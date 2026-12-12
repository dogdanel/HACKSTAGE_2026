"""Test: o mostra de 10 s, comprimata mp3 32k, filtrata ca la radio si cu zgomot, e gasita la pozitia corecta;
o alta 'piesa' nu e confundata. Uz: python test_fp.py"""
import os, subprocess, tempfile, wave
import numpy as np
import fp


def song(path, seed, seconds=60):
    """Muzica sintetica fara repetitii: acorduri aleatoare de 0,25-0,5 s, cu atac si decadere."""
    rng = np.random.default_rng(seed)
    y, t = np.zeros(int(fp.SR * seconds), np.float32), 0
    while t < y.size:
        n = int(fp.SR * rng.uniform(0.25, 0.5))
        tt = np.arange(min(n, y.size - t)) / fp.SR
        for f in 110 * 2 ** (rng.integers(0, 36, 3) / 12):
            y[t:t + tt.size] += np.sin(2 * np.pi * f * tt) * np.exp(-tt * 4)
        t += n
    y = (y / np.abs(y).max() * 0.8 * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(fp.SR); w.writeframes(y.tobytes())


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:  # sqlite tine fisierul deschis pe Windows
        fp.DB, fp.FPDIR = os.path.join(d, "t.db"), d
        a, b, q = (os.path.join(d, x) for x in ("a.wav", "b.wav", "q.mp3"))
        song(a, 1); song(b, 2)
        fp.add(a, "Test", "A"); fp.add(b, "Test", "B")
        idx = fp.load_index(fp.db())
        subprocess.run(["ffmpeg", "-v", "error", "-ss", "23", "-t", "10", "-i", a, "-af", "highpass=f=200,lowpass=f=3500",
                        "-b:a", "32k", q], check=True)
        y = fp.decode(q)
        y = y + np.random.default_rng(0).normal(0, 0.1, y.size).astype(np.float32)
        r = fp.match(fp.fingerprint(y)[0], idx)
        assert r["song_id"] == 1 and abs(r["offset_s"] - 23) < 0.5, r
        song(q.replace(".mp3", "c.wav"), 3)
        r2 = fp.match(fp.fingerprint(fp.decode(q.replace(".mp3", "c.wav"), 10))[0], idx)
        assert not r2 or r2["song_id"] is None, r2
        print("OK", r, r2)

    # artist si titlu din metadatele YouTube (pentru "Adauga piesa")
    from monitor import guess_artist_title as g
    assert g({"track": "Ruleta", "artist": "INNA", "title": "x"}) == ("INNA", "Ruleta")
    assert g({"title": "Tzanca Uraganu - Bun venit in lumea mea [video oficial] 2026"}) == ("Tzanca Uraganu", "Bun venit in lumea mea 2026")
    assert g({"title": "Atâtea inimi (Official Video)", "uploader": "Holy Molly - Topic"}) == ("Holy Molly", "Atâtea inimi")
    print("OK artist/titlu")
