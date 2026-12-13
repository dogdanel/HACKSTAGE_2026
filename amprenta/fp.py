"""Amprenta audio (constelatie de varfuri + hash pe perechi, metoda Wang 2003), doar numpy + ffmpeg.

Uz:
  python fp.py add <fisier|url_youtube> --artist "X" --title "Y"   amprenteaza o piesa (audio-ul descarcat se sterge)
  python fp.py match <fisier|url_stream> [--seconds 10]            cauta piesa in baza
  python fp.py list
"""
import argparse, json, os, sqlite3, subprocess, sys, tempfile, glob
from collections import Counter, defaultdict
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as win

SR, NFFT, HOP = 11025, 1024, 256          # un cadru = 23,2 ms
FMIN, FMAX = 3, 512                        # ~30 Hz .. 5,5 kHz, merge si pe stream-uri mp3 slabe
NBR_T, NBR_F = 15, 25                      # vecinatatea pentru maxim local (cadre, binuri)
PEAKS_PER_SEC, FAN, DT_MAX = 25, 6, 63
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "amprente.db")
REAL_DB = DB   # doar baza reala importa amprentele din repo (testele isi muta DB-ul)
FPDIR = os.path.join(HERE, "data", "fp")          # imaginile pieselor noi: in volum, ca sa nu se piarda la deploy
FPDIR_REPO = os.path.join(HERE, "static", "fp")   # imaginile pieselor din repo
FRAME_S = HOP / SR


def decode(src, seconds=None, timeout=60):
    """Orice fisier sau URL (inclusiv stream radio) -> mono float32 la 11025 Hz."""
    # un fir per ffmpeg: implicit ia cate unul pe procesor (48 pe Railway) si 60 de capturi depasesc limita de 1000
    # de fire a containerului ("pthread_create() failed"); pentru 10 s de audio un fir ajunge
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-threads", "1", "-filter_threads", "1"]
    if src.startswith("http"):
        cmd += ["-reconnect", "1", "-rw_timeout", "8000000", "-user_agent", "Mozilla/5.0"]
    cmd += ["-i", src]
    if seconds:
        cmd += ["-t", str(seconds)]
    cmd += ["-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if not r.stdout:
        err = (r.stderr.decode("utf-8", "replace").strip().splitlines() or ["fara audio"])[-1]
        # serverele Shoutcast v1 dau pagina HTML pe "/"; stream-ul e pe "/;"
        if src.startswith("http") and src.endswith("/") and "Invalid data" in err:
            return decode(src + ";", seconds, timeout)
        raise RuntimeError(err.replace("Error opening input files: ", "")
                           .replace("Error number -138 occurred", "serverul nu raspunde (timeout)")[:120])
    return np.frombuffer(r.stdout, "<i2").astype(np.float32) / 32768.0


def spectrogram(y):
    if y.size < NFFT:
        return np.zeros((0, FMAX - FMIN), np.float32)
    frames = win(y, NFFT)[::HOP] * np.hanning(NFFT).astype(np.float32)
    return 20 * np.log10(np.abs(np.fft.rfft(frames, axis=1))[:, FMIN:FMAX] + 1e-6)


def _maxfilt(S):
    """Maxim pe dreptunghi NBR_T x NBR_F, separabil (intai timp, apoi frecventa)."""
    pt, pf = NBR_T // 2, NBR_F // 2
    a = np.pad(S, ((pt, pt), (0, 0)), constant_values=-np.inf)
    a = win(a, NBR_T, axis=0).max(-1)
    a = np.pad(a, ((0, 0), (pf, pf)), constant_values=-np.inf)
    return win(a, NBR_F, axis=1).max(-1)


def peaks(S):
    """Varfuri (cadru, bin), cele mai puternice PEAKS_PER_SEC pe fiecare secunda."""
    if S.shape[0] == 0:
        return np.zeros((0, 2), int)
    m = (S == _maxfilt(S)) & (S > np.median(S) + 10)
    t, f = np.nonzero(m)
    amp = S[t, f]
    per = int(round(1 / FRAME_S))
    keep = []
    for b in np.unique(t // per):
        idx = np.nonzero(t // per == b)[0]
        keep.extend(idx[np.argsort(amp[idx])[::-1][:PEAKS_PER_SEC]])
    keep = np.sort(np.array(keep, int))
    p = np.stack([t[keep], f[keep]], 1)
    return p[np.lexsort((p[:, 1], p[:, 0]))]


def hashes(p):
    """(hash, cadru_ancora): hash = f1(9b) | f2(9b) | dt(6b)."""
    out = []
    n = len(p)
    for i in range(n):
        t1, f1 = p[i]
        k = 0
        for j in range(i + 1, n):
            dt = p[j, 0] - t1
            if dt > DT_MAX:
                break
            if dt < 1:
                continue
            out.append(((int(f1) << 15) | (int(p[j, 1]) << 6) | int(dt), int(t1)))
            k += 1
            if k == FAN:
                break
    return out


def fingerprint(y):
    S = spectrogram(y)
    p = peaks(S)
    return hashes(p), S, p


# ---------- baza de date ----------
def db(path=None):
    path = path or DB
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = sqlite3.connect(path, timeout=30, check_same_thread=False)
    c.executescript("""
      PRAGMA journal_mode=WAL;
      CREATE TABLE IF NOT EXISTS songs(id INTEGER PRIMARY KEY, artist TEXT, title TEXT, source TEXT, seconds REAL, n_hashes INT);
      CREATE TABLE IF NOT EXISTS hashes(hash INTEGER, song_id INTEGER, t INTEGER);
      CREATE INDEX IF NOT EXISTS ix_hash ON hashes(hash);
      CREATE TABLE IF NOT EXISTS detections(ts REAL, station TEXT, song_id INTEGER, score INT, offset_s REAL);
      CREATE INDEX IF NOT EXISTS ix_det ON detections(station, song_id, ts);
      CREATE TABLE IF NOT EXISTS station_status(station TEXT PRIMARY KEY, url TEXT, ts REAL, ok INT, note TEXT);
    """)
    if path == REAL_DB and not c.execute("SELECT 1 FROM songs LIMIT 1").fetchone() and os.path.exists(SHARED + ".npz"):
        import_shared(c)   # baza noua (alt laptop din echipa): ia amprentele urcate in repo
    return c


# ---------- amprentele din repo (fara audio: doar hash-uri si metadate) ----------
SHARED = os.path.join(HERE, "amprente", "amprente")


def export_shared(c):
    os.makedirs(os.path.dirname(SHARED), exist_ok=True)
    songs = [dict(zip(("id", "artist", "title", "source", "seconds", "n_hashes"), r)) for r in c.execute("SELECT * FROM songs ORDER BY id")]
    with open(SHARED + ".json", "w", encoding="utf-8") as f:
        json.dump(songs, f, ensure_ascii=False, indent=1)
    h = np.array(c.execute("SELECT hash, song_id, t FROM hashes").fetchall(), dtype=np.int64)
    np.savez_compressed(SHARED + ".npz", hash=h[:, 0], song_id=h[:, 1].astype(np.int32), t=h[:, 2].astype(np.int32))
    return len(songs), len(h)


def import_shared(c):
    with open(SHARED + ".json", encoding="utf-8") as f:
        songs = json.load(f)
    z = np.load(SHARED + ".npz")
    with c:
        c.executemany("INSERT OR IGNORE INTO songs VALUES (:id,:artist,:title,:source,:seconds,:n_hashes)", songs)
        c.executemany("INSERT INTO hashes VALUES (?,?,?)", zip(z["hash"].tolist(), z["song_id"].tolist(), z["t"].tolist()))
    return len(songs), len(z["hash"])


def load_index(c):
    """Toate hash-urile in memorie: hash -> [(song_id, t)]. Pentru zeci de piese e instant."""
    idx = defaultdict(list)
    for h, s, t in c.execute("SELECT hash, song_id, t FROM hashes"):
        idx[h].append((s, t))
    return idx


def match(query_hashes, idx, min_score=12):
    """Cea mai buna piesa dupa histograma decalajelor (t_piesa - t_mostra), binuri de 2 cadre."""
    votes = Counter()
    for h, tq in query_hashes:
        for s, ts in idx.get(h, ()):
            votes[(s, (ts - tq) // 2)] += 1
    if not votes:
        return None
    best = {}
    for (s, d), n in votes.items():
        if n > best.get(s, (0, 0))[0]:
            best[s] = (n, d)
    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
    s, (n, d) = ranked[0]
    second = ranked[1][1][0] if len(ranked) > 1 else 0
    if n < min_score or n < 2 * second:
        return {"song_id": None, "score": n}
    return {"song_id": s, "score": n, "offset_s": round(d * 2 * FRAME_S, 1)}


def fingerprint_png(S, p, path, seconds=20):
    """Imaginea amprentei: spectrograma in gri + varfurile constelatiei."""
    from PIL import Image, ImageDraw
    n = min(S.shape[0], int(seconds / FRAME_S))
    s = S[:n].T[::-1]
    s = np.clip((s - np.percentile(s, 5)) / (np.ptp(s) + 1e-6) * 255 * 0.6, 0, 255).astype(np.uint8)
    W, H = 900, 260
    img = Image.fromarray(s).resize((W, H)).convert("RGB")
    d = ImageDraw.Draw(img)
    sx, sy = W / max(n, 1), H / (FMAX - FMIN)
    for t, f in p[p[:, 0] < n]:
        x, yy = t * sx, H - f * sy
        d.ellipse((x - 2, yy - 2, x + 2, yy + 2), fill=(183, 169, 133))
    img.save(path)


def youtube_audio(url, tmp):
    # fara -x: ffmpeg citeste direct webm/m4a; node rezolva provocarile JS ale YouTube
    # --no-playlist: un link "&list=RD..." (Mix) ar descarca altfel tot playlist-ul, la nesfarsit
    # --newline: progresul pe linii separate, ca sa apara live in jurnalul din pagina
    subprocess.run([sys.executable, "-m", "yt_dlp", "--newline", "--no-playlist", "--no-warnings", "--js-runtimes", "node",
                    "-f", "bestaudio", "-o", os.path.join(tmp, "a.%(ext)s"), url], check=True)
    return glob.glob(os.path.join(tmp, "a.*"))[0]


def add(src, artist, title, source=None):
    c = db()
    with tempfile.TemporaryDirectory() as tmp:   # audio-ul descarcat nu ramane pe disc, doar amprenta
        print("etapa: descarc", flush=True)  # monitor.py citeste etapele pentru bara de incarcare din pagina
        path = youtube_audio(src, tmp) if src.startswith("http") else src
        print("etapa: decodez", flush=True)
        y = decode(path)
    if y.size < SR * 5:
        sys.exit(f"audio prea scurt sau nedecodabil: {src}")
    print("etapa: amprentez", flush=True)
    hs, S, p = fingerprint(y)
    sid = c.execute("INSERT INTO songs(artist,title,source,seconds,n_hashes) VALUES(?,?,?,?,?)",
                    (artist, title, source or src, y.size / SR, len(hs))).lastrowid
    c.executemany("INSERT INTO hashes VALUES(?,?,?)", [(h, sid, t) for h, t in hs])
    c.commit()
    os.makedirs(FPDIR, exist_ok=True)
    fingerprint_png(S, p, os.path.join(FPDIR, f"{sid}.png"))
    print(f"#{sid} {artist} - {title}: {y.size / SR:.0f} s, {len(p)} varfuri, {len(hs)} hash-uri")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("src"); a.add_argument("--artist", required=True); a.add_argument("--title", required=True)
    a.add_argument("--source", help="ce se noteaza ca sursa (pentru fisiere urcate: numele lor, nu calea temporara)")
    m = sub.add_parser("match"); m.add_argument("src"); m.add_argument("--seconds", type=float, default=10)
    sub.add_parser("list")
    sub.add_parser("export", help="scrie amprentele in amprente/ (pentru repo)")
    args = ap.parse_args()
    if args.cmd == "export":
        print("exportat: %d piese, %d hash-uri" % export_shared(db()))
        return
    if args.cmd == "add":
        add(args.src, args.artist, args.title, args.source)
    elif args.cmd == "match":
        c = db()
        hs, _, _ = fingerprint(decode(args.src, args.seconds))
        r = match(hs, load_index(c))
        if r and r["song_id"]:
            a_, t_ = c.execute("SELECT artist,title FROM songs WHERE id=?", (r["song_id"],)).fetchone()
            print(f"{a_} - {t_} (scor {r['score']}, la {r['offset_s']} s in piesa)")
        else:
            print(f"nicio potrivire ({r})")
    else:
        for row in db().execute("SELECT id,artist,title,round(seconds),n_hashes FROM songs"):
            print(*row, sep=" | ")


if __name__ == "__main__":
    main()
