"""Monitorizare radio si TV: posturile sunt ascultate pe rand, cate 10 s (acelasi post cel mai des la 30 s), mostra se amprenteaza si se cauta in baza.
Porneste si dashboard-ul pe http://localhost:8040.

Uz:
  python monitor.py                  # toate posturile RO, maximum 150 de capturi simultane
  python monitor.py --limit 60       # doar primele 60 dupa popularitate
  python monitor.py --refresh        # reia lista de posturi de pe radio-browser.info
"""
from collections import Counter
from urllib.parse import urlparse, parse_qs
import argparse, heapq, hmac, json, os, random, re, secrets, subprocess, sys, tempfile, threading, time, urllib.request
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import fp, locuri
import functools, mimetypes
from urllib.parse import quote, unquote, urlencode
import base64, binascii, shutil

ROOT = os.path.dirname(fp.HERE)  # radacina repo-ului: google_login.py si studio/
sys.path.insert(0, ROOT)
import google_login
import fanpulse
sys.path.insert(0, os.path.join(ROOT, "planner"))
import planner, smartlink
sys.path.insert(0, os.path.join(ROOT, "auth"))
import oauth
import html
from datetime import date, datetime

STUDIO = os.path.join(ROOT, "studio")
with open(os.path.join(STUDIO, "genuri.json"), encoding="utf-8") as f:
    GENURI = json.load(f)  # punctele colorate de pe sliderele Studio; un gen nou = o linie in genuri.json
STUDIO_OUT = os.path.realpath(os.path.join(STUDIO, "output"))
DATE = re.compile(r"^[\w .\-/]{0,16}$")   # data lansarii pe sticker, ex. 05.03 (gol = fara sticker)
START = re.compile(r"^(\d{1,2}:[0-5]\d|\d{1,4})$")
studio_job = {"running": False, "url": None, "ok": None, "dir": None, "log": []}
studio_lock = threading.Lock()
# Cele ~930 de posturi + TV ocupa toata reteaua: o descarcare YouTube nu mai trece deloc (masurat: >90 s doar
# pentru informatiile clipului). Cat timp Studio sau "Adauga piesa" descarca, monitorul ia o pauza.
FREE, BUSY, busy_lock = threading.Event(), set(), threading.Lock()
FREE.set()


def pause(key, on):
    with busy_lock:
        (BUSY.add if on else BUSY.discard)(key)
        FREE.clear() if BUSY else FREE.set()

STATIONS = os.path.join(fp.HERE, "data", "stations_raw.json")
API = "https://de1.api.radio-browser.info/json/stations/bycountrycodeexact/RO?hidebroken=true&order=clickcount&reverse=true&limit=2000"
SAME_AIRING_S = 300   # aceeasi piesa pe acelasi post in 5 min = aceeasi difuzare


def stations(refresh=False, limit=60):
    if refresh or not os.path.exists(STATIONS):
        req = urllib.request.Request(API, headers={"User-Agent": "hackstage-amprenta/0.1"})
        with urllib.request.urlopen(req, timeout=30) as r, open(STATIONS, "wb") as f:
            f.write(r.read())
    seen, out = set(), []
    for s in json.load(open(STATIONS, encoding="utf-8")):
        u = s.get("url_resolved") or s.get("url")
        if u and u not in seen and s.get("lastcheckok", 1):
            seen.add(u)
            out.append({"name": s["name"].strip(), "url": u})
    return out[:limit] if limit else out


class Monitor:
    def __init__(self, window=10, every=30, parallel=150):
        self.window, self.every = window, every
        self.c = fp.db()
        self.lock = threading.Lock()
        self.idx = fp.load_index(self.c)
        threading.Thread(target=self.reload, daemon=True).start()

    def reload(self):
        """Piesele adaugate cu fp.py add cat timp merge monitorul intra in cautare in cel mult 30 s."""
        n = None
        while True:
            with self.lock:
                m = self.c.execute("SELECT count(*), coalesce(max(id), 0) FROM songs").fetchone()  # si sterse+adaugate
                if m != n:
                    self.idx, n = fp.load_index(self.c), m
            time.sleep(self.every)

    def write(self, sql, args):
        with self.lock:
            self.c.execute(sql, args)
            self.c.commit()

    def check(self, st, t0, y):
        """Amprenteaza o mostra, cauta piesa, scrie difuzarea si starea postului."""
        hs, _, _ = fp.fingerprint(y)
        r = fp.match(hs, self.idx)
        note = "liniste/vorba" if not hs else ""
        if r and r["song_id"]:
            # regula: o difuzare se numara o singura data pe post. Verificarea se face in baza (rezista la reporniri):
            # aceeasi piesa pe acelasi post in ultimele 5 min SAU cu acelasi moment de inceput (+-60 s) = aceeasi difuzare.
            self.write("INSERT INTO detections SELECT ?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM detections "
                       "WHERE station=? AND song_id=? AND (ts > ? OR abs((ts - offset_s) - ?) < 60))",
                       (t0, st["name"], r["song_id"], r["score"], r["offset_s"],
                        st["name"], r["song_id"], t0 - SAME_AIRING_S, t0 - r["offset_s"]))
            note = f"piesa #{r['song_id']} scor {r['score']}"
        self.write("INSERT OR REPLACE INTO station_status VALUES(?,?,?,?,?)", (st["name"], st["url"], t0, 1, note))
        return r

    def fail(self, st, t0, e):
        self.write("INSERT OR REPLACE INTO station_status VALUES(?,?,?,?,?)", (st["name"], st["url"], t0, 0, str(e)[:120]))

    def listen_all(self, sts, workers):
        """Radio: `workers` fire iau pe rand postul caruia i-a venit randul (conectare noua, 10 s de audio, apoi
        inapoi in coada peste 30 s). Un fir pe post ar insemna ~900 de fire: pe Railway limita de procese a
        containerului le opreste, iar ffmpeg nu mai poate porni."""
        now = time.time()
        due = [(now + random.uniform(0, self.every), i) for i in range(len(sts))]   # posturile nu pornesc toate odata
        heapq.heapify(due)
        lock = threading.Lock()

        def work():
            while True:
                FREE.wait()
                with lock:
                    when, i = heapq.heappop(due)
                time.sleep(max(0, when - time.time()))
                st, t0 = sts[i], time.time()
                try:   # conectarea la un stream dureaza pana la ~30 s, de aici marja
                    y = fp.decode(st["url"], self.window, timeout=self.window + 35)
                    if y.size < fp.SR * self.window * 0.8:
                        raise RuntimeError(f"doar {y.size / fp.SR:.1f} s audio")
                    self.check(st, t0, y)
                except Exception as e:
                    self.fail(st, t0, e)
                with lock:
                    heapq.heappush(due, (max(t0 + self.every, time.time() + 1), i))

        for _ in range(min(workers, len(sts))):
            threading.Thread(target=work, daemon=True).start()

    def listen_tv(self, st):
        """TV: conexiune tinuta deschisa (HLS aduce oricum video+audio in aceleasi segmente, reconectarea dureaza ~60 s).
        Din fluxul continuu se ia ultimele 10 s la fiecare 30 s."""
        need = fp.SR * 2 * self.window
        while True:
            FREE.wait()
            cmd = ["ffmpeg", "-v", "error", "-nostdin", "-threads", "1", "-filter_threads", "1", "-user_agent", "Mozilla/5.0"]
            if st.get("referer"):
                cmd += ["-referer", st["referer"]]
            cmd += ["-i", st["url"], "-vn", "-ac", "1", "-ar", str(fp.SR), "-f", "s16le", "-"]
            errf = tempfile.TemporaryFile()   # nu PIPE: un stderr necitit umple bufferul si blocheaza ffmpeg
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errf)
            buf, last = bytearray(), time.time()
            while True:
                chunk = p.stdout.read(fp.SR * 2)   # ~1 s de audio
                if not chunk or not FREE.is_set():
                    break
                buf += chunk
                del buf[:-need]
                if time.time() - last >= self.every and len(buf) >= need * 0.8:
                    last = time.time()
                    try:
                        self.check(st, last, (fp.np.frombuffer(bytes(buf), "<i2").astype(fp.np.float32) / 32768.0))
                    except Exception as e:
                        self.fail(st, last, e)
            p.kill()
            p.wait()
            errf.seek(0)
            err = (errf.read().decode("utf-8", "replace").strip().splitlines() or ["stream oprit"])[-1]
            errf.close()
            if not FREE.is_set():
                continue   # oprit de noi pentru o descarcare YouTube, nu cazut
            self.fail(st, time.time(), err.replace("Error number -138 occurred", "serverul nu raspunde (timeout)"))
            time.sleep(15)


def tv_channels():
    """Canalele TV de muzica, cu adresele oficiale din player-ele site-urilor lor (tv.json)."""
    path = os.path.join(fp.HERE, "tv.json")
    if not os.path.exists(path):
        return []
    return [{**c, "name": re.sub(r"\s*TV$", "", c["name"]) + " · TV"} for c in json.load(open(path, encoding="utf-8"))]


def state():
    c = fp.db()
    songs = [dict(zip(("id", "artist", "title", "seconds", "source"), r)) for r in c.execute("SELECT id,artist,title,seconds,source FROM songs")]
    for s in songs:   # id-ul clipului YouTube, pentru imaginea piesei
        m = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", s.pop("source") or "")
        s["yt"] = m.group(1) if m else None
    day = dict(c.execute("SELECT song_id, count(*) FROM detections WHERE ts > ? GROUP BY song_id", (time.time() - 86400,)))
    for s in songs:
        s["plays"], s["stations"] = c.execute(
            "SELECT count(*), count(DISTINCT station) FROM detections WHERE song_id=?", (s["id"],)).fetchone()
        s["plays_24h"] = day.get(s["id"], 0)   # cifra din coltul piesei, ca "24 h" din fereastra piesei
    det = [dict(zip(("ts", "station", "song_id", "score", "offset_s"), r))
           for r in c.execute("SELECT * FROM detections WHERE ts > ? ORDER BY ts DESC LIMIT 500", (time.time() - 7200,))]
    sts = [dict(zip(("name", "url", "ts", "ok", "note"), r))
           for r in c.execute("SELECT * FROM station_status ORDER BY station")]
    return {"now": time.time(), "songs": songs, "detections": det, "stations": sts, "jobs": list(JOBS.values())}


_LOC = None
MON, TOKEN, PORT = None, "", 8040
APP_DIR = os.path.join(fp.HERE, "..", "android", "build")


def station_loc(name):
    """[lat, lon] pentru harta sau None (retele nationale, doar online, TV)."""
    global _LOC
    if _LOC is None:
        _LOC = {x["name"].strip(): locuri.locate(x) for x in json.load(open(STATIONS, encoding="utf-8"))} if os.path.exists(STATIONS) else {}
    if name.endswith(" · Live"):
        return locuri.LOCATII.get(locuri._norm(name[:-7]).strip())
    return _LOC.get(name)


def song_stats(song_id, t_from, t_to):
    """Statistici pentru o piesa intr-o perioada: posturi descrescator, serie in timp, trend fata de perioada anterioara."""
    from datetime import datetime
    c = fp.db()
    span = t_to - t_from
    rows = c.execute("SELECT ts, station, offset_s FROM detections WHERE song_id=? AND ts>=? AND ts<? ORDER BY ts DESC",
                     (song_id, t_from, t_to)).fetchall()
    prev = c.execute("SELECT station, count(*) FROM detections WHERE song_id=? AND ts>=? AND ts<? GROUP BY station",
                     (song_id, t_from - span, t_from)).fetchall()
    prev_by = dict(prev)
    prev_total = sum(prev_by.values())
    by = Counter(st for _, st, _ in rows)
    stations = [{"station": st, "plays": n, "prev": prev_by.get(st, 0), "loc": station_loc(st)} for st, n in by.most_common()]
    # serie: pe ore pana la 2 zile, altfel pe zile (ora locala a laptopului = Europe/Bucharest)
    hourly = span <= 2 * 86400
    step = 3600 if hourly else 86400
    if hourly:
        start = t_from - t_from % 3600
    else:
        d0 = datetime.fromtimestamp(t_from).replace(hour=0, minute=0, second=0, microsecond=0)
        start = d0.timestamp()
    n = max(1, int((t_to - start + step - 1) // step))
    series = [{"t": start + i * step, "plays": 0} for i in range(n)]
    for ts, _, _ in rows:
        i = int((ts - start) // step)
        if 0 <= i < n:
            series[i]["plays"] += 1
    total = len(rows)
    if total == 0 and prev_total == 0:
        trend = "fara date"
    elif prev_total == 0:
        trend = "nou"
    else:
        ch = (total - prev_total) / prev_total
        trend = "in crestere" if ch >= 0.2 else "in scadere" if ch <= -0.2 else "stabil"
    assert sum(x["plays"] for x in series) == total == sum(by.values())
    return {"song_id": song_id, "from": t_from, "to": t_to, "total": total, "prev_total": prev_total,
            "change_pct": None if prev_total == 0 else round(100 * (total - prev_total) / prev_total),
            "trend": trend, "bucket": "ora" if hourly else "zi", "series": series, "stations": stations,
            "plays": [{"ts": ts, "station": st, "offset_s": off} for ts, st, off in rows[:12]]}


JOBS = {}   # piese in curs de amprentare, pornite din interfata
YT = re.compile(r"^https://(www\.|m\.)?(youtube\.com/watch\?v=|youtu\.be/)[\w-]{11}([&?][\w=&%.-]*)?$")


def delete_song(sid):
    """Sterge piesa, amprenta ei si difuzarile gasite. Intoarce False daca piesa nu exista."""
    c = fp.db()
    if not c.execute("DELETE FROM songs WHERE id=?", (sid,)).rowcount:
        return False
    c.execute("DELETE FROM hashes WHERE song_id=?", (sid,))
    c.execute("DELETE FROM detections WHERE song_id=?", (sid,))
    c.commit()
    try:
        os.remove(os.path.join(fp.FPDIR, f"{sid}.png"))
    except FileNotFoundError:
        pass
    if MON:
        with MON.lock:
            MON.idx = fp.load_index(MON.c)
    return True


def add_song(url, artist, title, source=None):
    key = str(time.time())
    JOBS[key] = {"title": title, "artist": artist, "status": "se descarca si se amprenteaza", "step": "", "since": time.time(), "log": []}
    p = subprocess.Popen([sys.executable, "-u", os.path.join(fp.HERE, "fp.py"), "add", url, "--artist", artist, "--title", title]
                         + (["--source", source] if source else []),
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    out = []
    pause(key, True)
    for line in p.stdout:  # etapele si tot ce scrie fp.py/yt-dlp ajung live in pagina prin /api/state
        if line.startswith("etapa: "):
            JOBS[key]["step"] = line[7:].strip()
            pause(key, JOBS[key]["step"] == "descarc")
        elif line.strip():
            out.append(line.strip())
        if line.strip():
            JOBS[key]["log"].append(time.strftime("%H:%M:%S ") + line.strip())
            del JOBS[key]["log"][:-60]
    pause(key, False)
    if not p.wait():
        threading.Thread(target=link_youtube, daemon=True).start()   # piesa din fisier: ii caut clipul pentru poza
    else:
        JOBS[key]["status"] = "esuat: " + (out or ["eroare necunoscuta"])[-1][:160]
        time.sleep(30)
    JOBS.pop(key, None)


def add_song_relay(url, artist, title):
    """Piesa din link YouTube: releul aduce audio-ul pe server, apoi amprenta ca la fisier; linkul ramane sursa piesei."""
    key = "releu " + str(time.time())
    JOBS[key] = {"title": title, "artist": artist, "status": "se descarca si se amprenteaza", "step": "releul aduce piesa",
                 "since": time.time(), "log": []}
    def log(m):
        JOBS[key]["log"].append(time.strftime("%H:%M:%S ") + m)
    with tempfile.TemporaryDirectory(dir=os.path.join(fp.HERE, "data")) as d:
        if not relay_fetch(url, log, wait=600, dest=d):
            JOBS[key]["status"] = "esuat: " + (JOBS[key]["log"] or ["releul nu a raspuns"])[-1][11:].lstrip("! ")[:160]
            time.sleep(30)
            return JOBS.pop(key, None)
        JOBS.pop(key, None)
        audio = next((os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(AUDIO_EXT)), None)
        if audio:
            add_song(audio, artist, title, url)


YT_LINK_TRIED = set()   # piesele pentru care am cautat deja clipul (o cautare costa 100 de unitati din 10.000/zi)


def find_youtube(artist, title):
    """Id-ul clipului YouTube al piesei, cautat prin YouTube Data API (cheia sau login-ul salvat), sau None."""
    key = os.environ.get("YT_API_KEY", "").strip()
    token = None if key else yt_login_token()
    if not (key or token):
        return None
    q = urlencode({"part": "snippet", "type": "video", "maxResults": 1, "q": f"{artist} {title}", **({"key": key} if key else {})})
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/search?" + q,
                                 headers={"Authorization": "Bearer " + token} if token else {})
    with urllib.request.urlopen(req, timeout=15) as r:
        items = json.load(r).get("items") or []
    return items[0]["id"]["videoId"] if items else None


def link_youtube():
    """Piesele adaugate din fisier nu au link YouTube: le caut clipul, ca pagina sa arate poza lui, nu spectrograma."""
    c = fp.db()
    for sid, artist, title, src in c.execute("SELECT id, artist, title, source FROM songs").fetchall():
        if sid in YT_LINK_TRIED or re.search(r"(?:v=|youtu\.be/)[\w-]{11}", src or ""):
            continue
        YT_LINK_TRIED.add(sid)
        try:
            vid = find_youtube(artist, title)
        except Exception as e:   # fara login sau cota terminata: piesa ramane cu spectrograma
            print("caut clipul piesei", sid, ":", e, flush=True)
            continue
        if vid:
            c.execute("UPDATE songs SET source = ? WHERE id = ?", (f"{src or ''} · https://www.youtube.com/watch?v={vid}", sid))
            c.commit()
            print(f"#{sid} {artist} - {title}: clipul YouTube {vid}", flush=True)


def report_csv(t_from, t_to, kind="rezumat", song_id=None):
    """Raport CSV pentru Excel (separator ; si BOM, ca Excel-ul romanesc sa-l deschida direct).
    rezumat = cate difuzari are fiecare piesa pe fiecare post; difuzari = fiecare detectie cu ora ei."""
    import csv, io
    c = fp.db()
    where, args = "d.ts >= ? AND d.ts < ? AND d.score >= 0", [t_from, t_to]
    if song_id:
        where += " AND d.song_id = ?"
        args.append(song_id)
    day = lambda ts: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    if kind == "difuzari":
        w.writerow(["Data si ora", "Artist", "Piesa", "Post", "Minutul din piesa", "Scor potrivire"])
        for ts, artist, title, st, off, score in c.execute(
                f"SELECT d.ts,s.artist,s.title,d.station,d.offset_s,d.score FROM detections d JOIN songs s ON s.id=d.song_id WHERE {where} ORDER BY d.ts", args):
            w.writerow([day(ts), artist, title, st, f"{int(off // 60)}:{int(off % 60):02d}", score])
    else:
        w.writerow(["Artist", "Piesa", "Post", "Difuzari", "Prima difuzare", "Ultima difuzare"])
        for artist, title, st, n, a, b in c.execute(
                f"SELECT s.artist,s.title,d.station,COUNT(*),MIN(d.ts),MAX(d.ts) FROM detections d JOIN songs s ON s.id=d.song_id "
                f"WHERE {where} GROUP BY d.song_id,d.station ORDER BY s.artist,s.title,COUNT(*) DESC", args):
            w.writerow([artist, title, st, n, day(a), day(b)])
    return "﻿" + out.getvalue()


def location_sheet(loc, t_from, t_to, fmt="html"):
    """Fisa unei locatii fizice (telefonul cu Amprenta Live, statia "<loc> · Live"): piesele recunoscute acolo,
    pe piesa si pe fiecare difuzare. Coloana de autori ramane de completat: baza stie doar artistul."""
    import csv, html, io
    c, station = fp.db(), f"{loc} · Live"
    args = (station, t_from, t_to)
    summary = c.execute("SELECT s.artist,s.title,s.seconds,COUNT(*),MIN(d.ts),MAX(d.ts) FROM detections d JOIN songs s ON s.id=d.song_id "
                        "WHERE d.station=? AND d.ts>=? AND d.ts<? AND d.score>=0 GROUP BY d.song_id ORDER BY COUNT(*) DESC, s.artist", args).fetchall()
    plays = c.execute("SELECT d.ts,s.artist,s.title,d.offset_s,d.score FROM detections d JOIN songs s ON s.id=d.song_id "
                      "WHERE d.station=? AND d.ts>=? AND d.ts<? AND d.score>=0 ORDER BY d.ts", args).fetchall()
    day = lambda ts: time.strftime("%d.%m.%Y %H:%M", time.localtime(ts))
    mss = lambda x: "" if x is None else f"{int(max(0, x) // 60)}:{int(max(0, x) % 60):02d}"   # proba poate incepe inainte de piesa
    if fmt == "csv":
        out = io.StringIO()
        w = csv.writer(out, delimiter=";")
        w.writerow(["Locatie", loc]); w.writerow(["Perioada", f"{day(t_from)} - {day(t_to)}"]); w.writerow([])
        w.writerow(["Artist", "Piesa", "Autori (compozitor, textier)", "Durata piesei", "Difuzari", "Prima difuzare", "Ultima difuzare"])
        for artist, title, sec, n, a, b in summary:
            w.writerow([artist, title, "", mss(sec), n, day(a), day(b)])
        w.writerow([]); w.writerow(["Data si ora", "Artist", "Piesa", "Minutul din piesa", "Scor potrivire"])
        for ts, artist, title, off, score in plays:
            w.writerow([day(ts), artist, title, mss(off), score])
        return "\ufeff" + out.getvalue()
    e = html.escape
    rows = "".join(f"<tr><td>{e(a)}</td><td>{e(t)}</td><td class=fill></td><td>{mss(sec)}</td><td class=n>{n}</td><td>{day(x)}</td><td>{day(y)}</td></tr>"
                   for a, t, sec, n, x, y in summary) or "<tr><td colspan=7>Nicio piesă recunoscută în perioada aleasă.</td></tr>"
    det = "".join(f"<tr><td>{day(ts)}</td><td>{e(a)}</td><td>{e(t)}</td><td>{mss(off)}</td><td class=n>{sc}</td></tr>" for ts, a, t, off, sc in plays)
    total = sum(r[3] for r in summary)
    return f"""<!doctype html><html lang="ro"><head><meta charset="utf-8"><title>Fișa locației {e(loc)}</title>
<style>body{{font:14px/1.45 Helvetica,Arial,sans-serif;color:#111;max-width:1000px;margin:32px auto;padding:0 24px}}
h1{{font-size:26px;margin:0 0 4px}}h2{{font-size:17px;margin:32px 0 8px}}table{{width:100%;border-collapse:collapse}}
th,td{{border:1px solid #999;padding:6px 8px;text-align:left;vertical-align:top}}th{{background:#eee}}.n{{text-align:right}}
.fill{{min-width:160px}}.meta td{{border:0;padding:2px 12px 2px 0}}.note{{color:#444;font-size:12.5px;margin-top:24px}}
.sign{{margin-top:40px;display:flex;justify-content:space-between}}button{{font:inherit;padding:8px 16px;margin-bottom:16px}}
@media print{{button{{display:none}}body{{margin:0}}}}</style></head><body>
<button onclick="print()">Tipărește sau salvează PDF</button>
<h1>Fișa locației: {e(loc)}</h1>
<table class=meta><tr><td>Perioada</td><td><b>{day(t_from)} - {day(t_to)}</b></td></tr>
<tr><td>Piese distincte</td><td><b>{len(summary)}</b></td></tr><tr><td>Difuzări recunoscute</td><td><b>{total}</b></td></tr>
<tr><td>Generată la</td><td>{day(time.time())}</td></tr>
<tr><td>Organizator / utilizator</td><td>....................................................... CUI ....................</td></tr>
<tr><td>Eveniment</td><td>.......................................................................................</td></tr></table>
<h2>Piese difuzate</h2>
<table><tr><th>Artist</th><th>Piesa</th><th>Autori (compozitor, textier)</th><th>Durata</th><th>Difuzări</th><th>Prima</th><th>Ultima</th></tr>{rows}</table>
<h2>Fiecare difuzare</h2>
<table><tr><th>Data și ora</th><th>Artist</th><th>Piesa</th><th>Minutul din piesă</th><th>Scor</th></tr>{det}</table>
<p class=note>Generată automat de Amprenta: un telefon din locație cu aplicația Amprenta Live ascultă 12 secunde la fiecare 30 de secunde,
iar piesa e recunoscută prin amprentă audio. Sunt listate doar piesele din baza Amprenta; o piesă difuzată de mai multe ori la rând
se numără o singură dată. Lista e o evidență de lucru. Formularul cerut de organismele de gestiune colectivă (UCMR-ADA, CREDIDAM, UPFR)
se verifică la fiecare organism.</p>
<div class=sign><span>Întocmit: ..............................</span><span>Semnătura: ..............................</span></div>
</body></html>"""


JUNK = re.compile(r"\s*[\(\[][^\)\]]*(official|oficial|video|audio|lyric|versuri|visualizer|hd|4k)[^\)\]]*[\)\]]", re.I)


def guess_artist_title(info):
    """Artist si titlu dintr-un videoclip YouTube: campurile de muzica daca exista, altfel 'Artist - Titlu' din nume."""
    if info.get("track") and (info.get("artist") or info.get("creator")):
        return (info.get("artist") or info.get("creator")).strip(), info["track"].strip()
    title = JUNK.sub("", info.get("title", "")).strip()
    for sep in (" - ", " – ", " — ", " | "):
        if sep in title:
            artist, _, song = title.partition(sep)
            return artist.strip(), JUNK.sub("", song).strip()
    return (info.get("uploader") or info.get("channel") or "").removesuffix(" - Topic").strip(), title


YT_TTL, YT_ERR_TTL = 600, 300   # cifrele (vizualizari, like-uri) se reimprospateaza la 10 min; o eroare se tine minte 5 min
YT_CACHE = {}                    # url -> (cand, detalii sau exceptia); pagina cere detaliile la fiecare incarcare
YT_LOCK = threading.Lock()


def yt_info(url):
    """Detaliile clipului, din cache daca sunt mai noi de 10 min. Cu YT_API_KEY: YouTube Data API (merge si de pe
    server, unde yt-dlp e blocat cu "Sign in to confirm you're not a bot"), dar fara "cele mai redate" (heatmap)."""
    with YT_LOCK:
        t, d = YT_CACHE.get(url, (0, None))
    if time.time() - t < (YT_ERR_TTL if isinstance(d, Exception) else YT_TTL):
        if isinstance(d, Exception):
            raise d
        return d
    vid = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", url)
    try:
        key = os.environ.get("YT_API_KEY", "").strip()   # setata prin stdin din PowerShell poate avea \r\n la coada
        token = None if key or not vid else yt_login_token()   # fara cheie: login-ul Google al administratorului
        d = yt_api_info(vid.group(1), key, token) if vid and (key or token) else yt_dlp_info(url)
    except Exception as e:   # video privat, sters, retea, YouTube blocheaza serverul
        d = e
    with YT_LOCK:
        YT_CACHE[url] = (time.time(), d)
    if isinstance(d, Exception):
        raise d
    return d


def iso_seconds(text):
    """Durata din YouTube Data API ('PT2M50S', 'PT1H2M', 'P0D') -> secunde."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", text or "")
    if not m:
        return None
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + se


YT_LOGIN = os.path.join(fp.HERE, "data", "youtube_login.json")   # login-ul Google al administratorului, in volum
YT_LOGIN_LOCK = threading.Lock()


def save_yt_login(creds):
    """Pastreaza login-ul (cu refresh token) ca serverul sa citeasca detaliile clipurilor si dupa repornire."""
    if not creds or not getattr(creds, "refresh_token", None):
        print("login Google fara refresh token: nu il pastrez pentru detaliile YouTube", flush=True)
        return
    os.makedirs(os.path.dirname(YT_LOGIN), exist_ok=True)
    with YT_LOGIN_LOCK:
        with open(YT_LOGIN, "w", encoding="utf-8") as f:
            f.write(creds.to_json())
        try:
            os.chmod(YT_LOGIN, 0o600)
        except OSError:
            pass
        YT_CACHE.clear()   # erorile tinute minte (YouTube blocat) nu mai sunt valabile
    print("login Google pastrat pentru detaliile YouTube", flush=True)


def yt_login_token():
    """Token de acces din login-ul salvat (reimprospatat cand expira); None daca nu exista login."""
    if not os.path.isfile(YT_LOGIN):
        return None
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from google.auth.exceptions import RefreshError
    with YT_LOGIN_LOCK:
        creds = Credentials.from_authorized_user_file(YT_LOGIN, google_login.SCOPES)
        if not creds.valid:
            try:
                creds.refresh(Request())
            except RefreshError as e:   # in modul Testing, Google expira login-ul dupa 7 zile
                raise RuntimeError("login-ul Google al serverului a expirat: conecteaza-te din nou ca administrator") from e
            with open(YT_LOGIN, "w", encoding="utf-8") as f:
                f.write(creds.to_json())
        return creds.token


SERVER_VIDEOS = {"t": 0.0, "d": None}   # ultimele clipuri ale canalului din login-ul salvat, tinute 10 min


def server_videos():
    """Canalul si ultimele 3 clipuri ale contului Google salvat pe server (login-ul administratorului), sau None."""
    if time.time() - SERVER_VIDEOS["t"] < YT_TTL:
        return SERVER_VIDEOS["d"]
    if not yt_login_token():   # reimprospateaza si salveaza tokenul; None fara login
        return None
    from google.oauth2.credentials import Credentials
    d = google_login.latest_videos(Credentials.from_authorized_user_file(YT_LOGIN, google_login.SCOPES))
    SERVER_VIDEOS.update(t=time.time(), d=d)
    return d


def session_token(headers):
    """Tokenul login-ului Google din pagina (cookie), reimprospatat daca a expirat; None fara login."""
    creds = google_login.SESSIONS.get(google_login.session_id(headers, PORT))
    if not creds:
        return None
    if not creds.valid:
        from google.auth.transport.requests import Request
        try:
            creds.refresh(Request())
        except Exception:   # login expirat sau revocat: ca un vizitator nelogat
            return None
    return creds.token


def yt_api_info(vid, key=None, token=None):
    """Aceleasi campuri ca yt_dlp_info, din YouTube Data API v3 (1 unitate din cele 10.000 gratuite pe zi),
    cu cheia API sau cu tokenul login-ului Google."""
    q = urlencode({"part": "snippet,statistics,contentDetails", "id": vid, **({"key": key} if key else {})})
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/videos?" + q,
                                 headers={"Authorization": "Bearer " + token} if token else {})
    with urllib.request.urlopen(req, timeout=15) as r:
        items = json.load(r).get("items") or []
    if not items:
        raise RuntimeError("clipul nu exista sau e privat")
    sn, st, cd = items[0]["snippet"], items[0].get("statistics", {}), items[0].get("contentDetails", {})
    num = lambda k: int(st[k]) if st.get(k, "").isdigit() else None   # like-urile ascunse lipsesc
    artist, title = guess_artist_title({"title": sn.get("title", ""), "channel": sn.get("channelTitle", "")})
    return {"artist": artist[:120], "title": title[:120], "channel": sn.get("channelTitle"),
            "views": num("viewCount"), "likes": num("likeCount"), "comments": num("commentCount"),
            "uploaded": (sn.get("publishedAt") or "")[:10].replace("-", "") or None,
            "duration": iso_seconds(cd.get("duration")), "id": vid, "full_title": sn.get("title"), "heatmap": []}


def yt_dlp_info(url):
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=False)
    artist, title = guess_artist_title(info)
    return {"artist": artist[:120], "title": title[:120], "channel": info.get("channel") or info.get("uploader"),
            "views": info.get("view_count"), "likes": info.get("like_count"), "comments": info.get("comment_count"),
            "uploaded": info.get("upload_date"), "duration": info.get("duration"), "id": info.get("id"),
            "full_title": info.get("title"),
            # "Cele mai redate" de pe YouTube: ~100 bucati din clip, value 0..1 = cat de des e reascultata bucata
            "heatmap": [[h["start_time"], h["end_time"], round(h["value"], 3)] for h in info.get("heatmap") or []]}


def video_stats(vid):
    """Tabloul de bord: ca yt_info, dar cu yt-dlp monitorul ia o pauza (reteaua e plina de posturi)."""
    url = "https://www.youtube.com/watch?v=" + vid
    if os.environ.get("YT_API_KEY", "").strip() or os.path.isfile(YT_LOGIN):
        return yt_info(url)
    with YT_LOCK:
        cached = time.time() - YT_CACHE.get(url, (0, None))[0] < YT_TTL
    if cached:
        return yt_info(url)
    pause("video", True)
    try:
        return yt_info(url)
    finally:
        pause("video", False)


AUDIO_EXT = (".mp3", ".wav", ".m4a", ".flac", ".ogg")
MEDIA_EXT = AUDIO_EXT + (".mp4", ".mov", ".m4v", ".webm")
# videoclipul urcat din pagina: orice format curent; Studio primeste mereu MP4 H.264 (Canvas si UGC il decodeaza repede)
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".mpg", ".mpeg", ".m2v", ".vob", ".wmv", ".asf",
             ".flv", ".3gp", ".ts", ".mts", ".m2ts", ".ogv")
VIDEO_MAX = 2 * 2**30            # 2 GB: un videoclip 4K de cateva minute
VIDEO_KEEP = (".mp4", ".mov", ".m4v")   # in aceste containere un clip H.264 ramane cum e, fara recodare
UPLOADS = {}                     # id -> {"path", "name"}: clipuri urcate, in asteptarea butonului Porneste
UPLOAD_TTL = 6 * 3600            # un clip urcat si nefolosit se sterge dupa 6 ore


def upload_dir():
    d = os.path.join(STUDIO, "input", "incarcate")   # run.py citeste doar fisierele din input/, nu si subfolderele
    os.makedirs(d, exist_ok=True)
    return d


def probe_video(path):
    """Ce contine fisierul, din antetul citit de ffmpeg: (durata in s sau None, codecul video sau None, are sunet)."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", path], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=60).stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.?\d*)", err)
    dur = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None
    v = re.search(r"Stream #\S+.*?: Video: (\w+)", err)
    return dur, v[1] if v else None, bool(re.search(r"Stream #\S+.*?: Audio:", err))


def prepare_video(src, dst_stem, log):
    """Videoclipul urcat -> <dst_stem>.mp4 (sau .mov/.m4v) H.264 pentru Studio. Clipurile H.264 din MP4/MOV raman
    cum sunt; restul (AVI, MKV, MPEG-2, WMV, VP9, HEVC...) se recodeaza la cel mult 1080p. Intoarce (cale, are sunet)."""
    dur, codec, has_audio = probe_video(src)
    if not codec:
        raise RuntimeError("fisierul urcat nu contine video (sau ffmpeg nu il poate citi)")
    ext = os.path.splitext(src)[1].lower()
    if codec == "h264" and ext in VIDEO_KEEP:
        dst = dst_stem + ext
        os.replace(src, dst)
        log(f"clip: {codec}, {dur or 0:.0f} s, il folosesc cum e")
        return dst, has_audio
    dst = dst_stem + ".mp4"
    if codec == "h264":   # H.264 in MKV, TS, FLV...: imaginea se copiaza (secunde, fara pierdere), doar sunetul devine AAC
        log(f"clip: {codec} in {ext[1:].upper()}, {dur or 0:.0f} s; il mut in MP4 fara sa recodez imaginea")
        p = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", src, "-map", "0:v:0",
                            "-map", "0:a:0?", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", dst],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
        if not p.returncode:
            os.remove(src)
            return dst, has_audio
        log("nu a mers fara recodare; il recodez")   # ex. H.264 10-bit sau fluxuri stricate: recodarea le repara
    log(f"clip: {codec}, {dur or 0:.0f} s; il convertesc in MP4 H.264 pentru Studio")
    # deinterlace doar cadrele marcate (DVD, MPEG-2 TV), cel mult 1080p, latime para; 8 fire: containerul are limita de procese
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-threads", "8", "-i", src,
           "-map", "0:v:0", "-map", "0:a:0?", "-vf", "bwdif=deint=interlaced,scale=-2:'min(1080,ih)'",
           "-filter_threads", "4", "-threads", "8",   # si la codare: implicit x264 ia un fir pe procesor (48 pe Railway)
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-progress", "pipe:1", dst]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    shown = 0
    for line in p.stdout:   # out_time_us=... de cateva ori pe secunda
        if dur and line.startswith("out_time_us=") and line[12:].strip().isdigit():
            pct = int(int(line[12:]) / 1e6 / dur * 100)
            if pct >= shown + 20:
                shown = pct - pct % 20
                log(f"convertesc clipul: {min(shown, 100)}%")
    err = p.stderr.read()
    if p.wait():
        if os.path.exists(dst):
            os.remove(dst)
        raise RuntimeError("nu am putut converti clipul: " + (err.strip().splitlines() or ["eroare ffmpeg"])[-1][:200])
    os.remove(src)
    log("clip convertit")
    return dst, has_audio


def clean_uploads():
    """Sterge clipurile urcate si nefolosite mai vechi de UPLOAD_TTL (si resturile .part ale incarcarilor rupte)."""
    d, now = upload_dir(), time.time()
    for k, u in list(UPLOADS.items()):
        if now - u["t"] > UPLOAD_TTL:
            UPLOADS.pop(k, None)
    keep = {os.path.basename(u["path"]) for u in UPLOADS.values()}
    for f in os.listdir(d):
        fp_ = os.path.join(d, f)
        if f not in keep and now - os.path.getmtime(fp_) > UPLOAD_TTL:
            os.remove(fp_)


def studio_extras(url, upload=None):
    """Pune in studio/input/ coperta (thumbnail-ul YouTube sau cea urcata), pentru teaser. Fara versuri si postari:
    Studio sare singur peste carusel, versurile din clipuri si descrieri (nu le vrem)."""
    inp = os.path.join(STUDIO, "input")
    old = os.path.join(inp, "vechi")
    os.makedirs(old, exist_ok=True)
    for f in os.listdir(inp):   # extrasele piesei trecute nu se amesteca cu piesa noua; se muta, nu se sterg
        if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".lrc", ".txt")):
            os.replace(os.path.join(inp, f), os.path.join(old, f))
    log = lambda m: studio_job["log"].append(time.strftime("%H:%M:%S ") + m)
    if upload and (upload.get("audio") or upload.get("video")):   # fisiere urcate din pagina: iau locul piesei de pe YouTube
        for f in os.listdir(inp):
            if f.lower().endswith(MEDIA_EXT):
                os.replace(os.path.join(inp, f), os.path.join(old, f))
    if upload and upload.get("audio"):
        with open(os.path.join(inp, upload["name"] + upload["ext"]), "wb") as f:
            f.write(upload["audio"])
        log(f"piesa: {upload['name']}{upload['ext']} ({len(upload['audio']) / 2**20:.1f} MiB), incarcata din pagina")
    if upload and upload.get("video"):
        stem = os.path.join(inp, upload["name"])
        log(f"videoclip: {upload['video_name']} ({os.path.getsize(upload['video']) / 2**20:.1f} MiB), incarcat din pagina")
        video, has_audio = prepare_video(upload["video"], stem, log)
        if not upload.get("audio"):   # doar clipul: sunetul piesei il iau din el, ca la descarcarea de pe YouTube
            if not has_audio:
                os.replace(video, os.path.join(old, os.path.basename(video)))
                raise RuntimeError("clipul nu are sunet: incarca si fisierul audio al piesei")
            subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", video, "-vn", "-q:a", "2",
                            stem + ".mp3"], check=True, timeout=600)
            log("piesa: sunetul luat din videoclip")
    if upload and upload.get("cover"):
        with open(os.path.join(inp, "coperta" + (".png" if upload["cover"].startswith(b"\x89PNG") else ".jpg")), "wb") as f:
            f.write(upload["cover"])
        log("coperta: cea incarcata din pagina")
    vid = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", url or "")
    for size in ("maxresdefault", "hqdefault") if vid and not (upload and upload.get("cover")) else ():   # maxres lipseste la unele clipuri
        try:
            data = urllib.request.urlopen(f"https://i.ytimg.com/vi/{vid.group(1)}/{size}.jpg", timeout=20).read()
            with open(os.path.join(inp, "coperta.jpg"), "wb") as f:
                f.write(data)
            log("coperta: am luat thumbnail-ul clipului de pe YouTube")
            break
        except OSError:
            pass


def data_url(value, magic, max_mb):
    """'data:...;base64,...' din pagina -> bytes. magic = inceputuri acceptate (None = orice); ValueError altfel."""
    if not value:
        return None
    raw = base64.b64decode(str(value).split(",", 1)[-1], validate=True)
    if len(raw) > max_mb * 2**20 or (magic and not raw.startswith(magic)):
        raise ValueError("fisier prea mare sau de alt tip")
    return raw


# ---------- releul YouTube: YouTube blocheaza serverele (Railway), asa ca un laptop cu releu.py descarca clipul si il urca aici ----------
RELAY = {"url": None, "done": False, "err": None, "seen": 0.0, "dir": None, "audio": False}   # cererea in asteptare; o singura piesa odata, ca Studio
RELAY_FAN = {"url": None, "info": None, "err": None}   # comentariile cerute releului pentru Fan Pulse (separat de Studio)
RELAY_ONLINE_SEC = 20                               # releul intreaba la 3 s; fara semn de atata timp e oprit


def relay_comments(url, wait=600):
    """Cere releului comentariile clipului (le ia yt-dlp de pe laptop) si le asteapta. -> info ca de la yt-dlp."""
    RELAY_FAN.update(url=url, info=None, err=None)
    t0 = time.time()
    while time.time() - t0 < wait and RELAY_FAN["info"] is None and not RELAY_FAN["err"]:
        time.sleep(1)
    info, err = RELAY_FAN["info"], RELAY_FAN["err"]
    RELAY_FAN.update(url=None, info=None)
    if info is None:
        raise RuntimeError("Releul nu a adus comentariile: " + (err or f"niciun laptop nu a raspuns in {wait // 60} minute"))
    return info


def relay_online():
    """Un laptop cu releu.py a intrebat serverul de curand: Studio poate primi iar linkuri YouTube."""
    return time.time() - RELAY["seen"] < RELAY_ONLINE_SEC
RELAY_MAX = 400 * 2**20                             # cat poate avea un fisier urcat de releu


def relay_fetch(url, log, wait=900, dest=None):
    """Lasa cererea pentru releu si asteapta clipul in studio/input/ (sau doar audio-ul, in dest, pentru amprenta).
    Intoarce True cand a venit tot."""
    if RELAY["url"]:   # releul aduce un singur clip odata
        log("! Releul aduce deja alt clip; incearca din nou peste un minut")
        return False
    if dest is None:
        inp = os.path.join(STUDIO, "input")
        os.makedirs(os.path.join(inp, "vechi"), exist_ok=True)
        for f in os.listdir(inp):   # ca download.py: piesa veche se muta in vechi/, nu se sterge
            if f.lower().endswith(MEDIA_EXT):
                os.replace(os.path.join(inp, f), os.path.join(inp, "vechi", f))
    RELAY.update(url=url, done=False, err=None, dir=dest, audio=dest is not None)
    log("YouTube nu lasa serverul sa descarce: astept laptopul cu releul (amprenta/releu.py) sa aduca clipul")
    t0 = time.time()
    while time.time() - t0 < wait and not RELAY["done"] and not RELAY["err"]:
        time.sleep(1)
    ok, err = RELAY["done"], RELAY["err"]
    RELAY.update(url=None, dir=None, audio=False)
    if not ok:
        log("! Releul nu a adus clipul: " + (err or f"niciun laptop cu releu.py nu a raspuns in {wait // 60} minute"))
    return ok


def run_studio(url, start, momente=3, data="", upload=None, greutati=None, variante=True):
    """Ruleaza studio/run.py ca proces separat si tine ultimele 200 de linii de log. Fara url: piesa urcata (upload)."""
    page_url = url   # coperta se ia tot de pe YouTube (thumbnail-ul nu e blocat)
    if url and os.environ.get("YT_RELAY"):
        got = relay_fetch(url, lambda m: studio_job["log"].append(time.strftime("%H:%M:%S ") + m))   # fara pauza: serverul doar asteapta
        if not got:
            return studio_job.update(running=False, ok=False, dir=None)
        url = ""   # clipul e deja in input/: run.py porneste fara descarcare
    # variante = hook-ul si in sped up si slowed + reverb (doar momentul 1, cateva secunde in plus)
    cmd = ([sys.executable, "-u", "run.py"] + ([url] if url else []) + ["--momente", str(momente)]
           + ([] if variante else ["--fara-variante"])
           + (["--start", start] if start else []) + (["--data", data] if data else [])
           + (["--greutati", ",".join(f"{w:g}" for w in greutati)] if greutati else []))
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    before = set(os.listdir(STUDIO_OUT)) if os.path.isdir(STUDIO_OUT) else set()
    ok = False
    pause("studio", True)
    studio_job["log"].append(time.strftime("%H:%M:%S ") + "monitorul radio/TV ia o pauza cat descarc de pe YouTube")
    try:
        studio_extras(page_url, upload)
    except OSError as e:
        studio_job["log"].append(f"! nu am putut pregati coperta/versurile: {e}")
    except (RuntimeError, subprocess.SubprocessError) as e:   # videoclipul urcat nu se poate folosi: Studio nu porneste
        studio_job["log"].append(time.strftime("%H:%M:%S ") + f"! {e}")
        pause("studio", False)
        return studio_job.update(running=False, ok=False, dir=None)
    try:
        p = subprocess.Popen(cmd, cwd=STUDIO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", env=env)
        for line in p.stdout:
            if line.startswith(("[h264 @", "! lipsește lyrics", "! lipsește input/postari")):
                continue   # avertismente inofensive ale decodorului video (cadre H.264 imperfecte), nu erori
            if "studio" in BUSY and line.strip() and not line.startswith(("descarc ", "WARNING")):
                pause("studio", False)
                studio_job["log"].append(time.strftime("%H:%M:%S ") + "descarcare gata: monitorul radio/TV asculta din nou")
            studio_job["log"].append(time.strftime("%H:%M:%S ") + line.rstrip())
            del studio_job["log"][:-200]
        ok = p.wait() == 0
    except OSError as e:
        studio_job["log"].append(f"Nu am putut porni Studio: {e}")
    pause("studio", False)
    dirs = [d for d in os.listdir(STUDIO_OUT) if os.path.isdir(os.path.join(STUDIO_OUT, d))] if os.path.isdir(STUDIO_OUT) else []
    # folderul piesei e cel nou aparut sau, daca piesa exista deja, cel modificat ultimul
    new = [d for d in dirs if d not in before] or sorted(dirs, key=lambda d: os.path.getmtime(os.path.join(STUDIO_OUT, d)))[-1:]
    studio_job.update(running=False, ok=ok, dir=new[0] if ok and new else None)


def last_studio_dir():
    """Ultimul rezultat Studio de pe disc (pe Railway, in volum): panoul il arata ca exemplu si dupa o repornire."""
    if not os.path.isdir(STUDIO_OUT):
        return None
    dirs = [d for d in os.listdir(STUDIO_OUT) if os.path.isdir(os.path.join(STUDIO_OUT, d))
            and any(f.endswith(".mp4") for f in os.listdir(os.path.join(STUDIO_OUT, d)))]
    return max(dirs, key=lambda d: os.path.getmtime(os.path.join(STUDIO_OUT, d))) if dirs else None


def studio_state():
    if studio_job["dir"] is None and studio_job["ok"] is None and not studio_job["running"]:   # dupa pornire: nicio rulare inca
        last = last_studio_dir()
        if last:
            studio_job.update(dir=last, ok=True, url="ultimul rezultat: " + last)
    d = studio_job["dir"]
    folder = os.path.join(STUDIO_OUT, d) if d else None
    files = sorted(os.listdir(folder)) if folder and os.path.isdir(folder) else []
    return {**{k: studio_job.get(k) for k in ("running", "url", "ok", "dir", "since")}, "log": studio_job["log"][-40:],
            "files": [{"name": f, "url": f"/studio/{quote(d)}/{quote(f)}"} for f in files], "genuri": GENURI}


fan_job = {"running": False, "url": None, "msg": "", "pct": 0, "total": None, "result": None, "error": None, "since": None}
fan_lock = threading.Lock()


def fan_state():
    """Rezultatul (mare) doar la final; in timpul analizei pagina cere starea de doua ori pe secunda."""
    return {k: v for k, v in fan_job.items() if k != "result" or not fan_job["running"]}


def fan_progress(m):
    """Mesajele yt-dlp -> pas + procent pentru bara din pagina Fani."""
    j, cap = fan_job, fanpulse.MAX_COMMENTS if isinstance(fanpulse.MAX_COMMENTS, int) else 10**9
    t, n = re.search(r"Downloading ~(\d+) comments", m), re.search(r"\((\d+)/~(\d+)\)", m)
    if m == "RETRY":
        j.update(msg="YouTube a refuzat cererea; reîncerc în câteva secunde")
    elif t:
        j.update(total=min(int(t.group(1)), cap), yt_total=int(t.group(1)), pct=20, msg=f"Clipul are ~{int(t.group(1))} comentarii; le iau pe toate")
    elif n:
        tot = j["total"] or min(int(n.group(2)), cap)
        k = min(int(n.group(1)), tot)
        j.update(pct=max(j["pct"], 20 + round(72 * k / max(tot, 1))), msg=f"Descarc comentariile: {k} din ~{tot} ({round(100 * k / max(tot, 1))}%)")
    elif "comment section" in m:
        j.update(pct=18, msg="Deschid secțiunea de comentarii")
    elif "JS challenges" in m:
        j.update(pct=max(j["pct"], 12), msg="Trec de verificarea YouTube")
    elif ": Downloading" in m and j["pct"] < 15:
        j.update(pct=j["pct"] + 2, msg="Citesc clipul de pe YouTube")


API_COMMENTS_MAX = 5000   # 50 de pagini x 100 = 50 de unitati din cele 10.000 gratuite pe zi


def api_comments(vid, key=None, token=None):
    """Comentariile clipului din YouTube Data API (commentThreads), in forma in care le da yt-dlp lui fanpulse.
    Merge de pe server, unde yt-dlp e blocat de YouTube ("Sign in to confirm you're not a bot")."""
    v = yt_api_info(vid, key, token)
    total = v.get("comments") or 0
    fan_job.update(total=min(total, API_COMMENTS_MAX) or None, yt_total=total or None, pct=20,
                   msg=f"Clipul are ~{total} comentarii; le iau prin YouTube API" if total else "Citesc comentariile prin YouTube API")
    head = {"Authorization": "Bearer " + token} if token else {}
    out, page = [], ""
    while len(out) < API_COMMENTS_MAX:
        q = urlencode({"part": "snippet,replies", "videoId": vid, "maxResults": 100, "order": "relevance",
                       "textFormat": "plainText", **({"pageToken": page} if page else {}), **({"key": key} if key else {})})
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    "https://www.googleapis.com/youtube/v3/commentThreads?" + q, headers=head), timeout=20) as r:
                d = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 403 and not out:   # comentarii oprite, cota zilei terminata sau login fara permisiunea de comentarii
                try:
                    why = json.load(e)["error"]["errors"][0]["reason"]
                except Exception:
                    why = "necunoscut"
                raise RuntimeError(f"YouTube nu da comentariile prin API ({why})") from e
            raise
        for it in d.get("items") or []:
            owner = it["snippet"].get("channelId")
            for c, parent in [(it["snippet"]["topLevelComment"], "root")] + [(x, it["id"]) for x in (it.get("replies") or {}).get("comments", [])]:
                sn = c["snippet"]
                out.append({"id": c["id"], "author": sn.get("authorDisplayName", ""), "text": sn.get("textOriginal") or sn.get("textDisplay", ""),
                            "like_count": sn.get("likeCount") or 0, "parent": parent,
                            "timestamp": int(datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00")).timestamp()) if sn.get("publishedAt") else None,
                            "author_is_uploader": bool(owner) and (sn.get("authorChannelId") or {}).get("value") == owner})
        tot = max(fan_job["total"] or 0, len(out))
        fan_job.update(pct=max(fan_job["pct"], 20 + round(72 * min(len(out), tot) / max(tot, 1))),
                       msg=f"Descarc comentariile: {len(out)} din ~{tot}")
        page = d.get("nextPageToken")
        if not page:
            break
    return {"title": v.get("full_title"), "duration": v.get("duration"), "comment_count": total, "comments": out[:API_COMMENTS_MAX]}


def run_fan(url):
    pause("fanpulse", True)   # comentariile vin tot de pe YouTube, ca la Studio
    try:
        vid = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", url)
        key = os.environ.get("YT_API_KEY", "").strip()
        info, err = None, None
        try:
            token = None if key or not vid else yt_login_token()   # fara cheie: login-ul Google salvat pe server
            if vid and (key or token):
                info = api_comments(vid.group(1), key, token)
        except Exception as e:   # API-ul refuza (permisiuni, cota): incerc releul
            err = e
        if info is None and relay_online():   # YouTube blocheaza yt-dlp pe server, nu si pe laptopul cu releul
            fan_job.update(pct=max(fan_job["pct"], 10), msg="Laptopul cu releul ia comentariile de pe YouTube")
            info = relay_comments(url)
        if info is None:
            if err:
                raise err
            info = fanpulse.fetch(url, fan_progress)
        pause("fanpulse", False)
        fan_job.update(pct=95, msg="Analizez tonul, cererile, orașele și superfanii")
        r = fan_cities(fanpulse.analyze_info(info))
        r["total"] = max(fan_job.get("yt_total") or 0, r["analyzed"])   # yt-dlp pune in comment_count doar cate a primit
        fan_job.update(result=r, msg="Gata", pct=100)
    except Exception as e:   # video privat, comentarii oprite, retea
        fan_job.update(error=re.sub(r"\x1b\[[\d;]*m", "", str(e))[:300], msg="Eroare")
    finally:
        pause("fanpulse", False)
        fan_job["running"] = False


def fan_cities(r):
    """Orasele pomenite in comentarii ("vino la Cluj!"), cu coordonatele de pe harta posturilor."""
    n = Counter()
    for c in r["comments"]:
        t = locuri._norm(c["text"])
        n.update({k for rx, k in locuri._RE if rx.search(t)})
    seen = {}
    for k, cnt in n.most_common():   # "bucharest" si "bucuresti" sunt acelasi punct
        loc = locuri.ORASE[k]
        if loc in seen:
            seen[loc]["plays"] += cnt
        else:
            seen[loc] = {"station": k.title(), "plays": cnt, "loc": list(loc)}
    return {**r, "cities": sorted(seen.values(), key=lambda x: -x["plays"])}


RELEASES = os.path.join(fp.HERE, "data", "lansari.json")   # in data/, ignorat de git: tine si emailurile fanilor
rel_lock = threading.Lock()


def load_releases():
    try:
        with open(RELEASES, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def save_releases(rs):
    with open(RELEASES + ".tmp", "w", encoding="utf-8") as f:
        json.dump(rs, f, ensure_ascii=False, indent=1)
    os.replace(RELEASES + ".tmp", RELEASES)   # scris intreg sau deloc


def release_view(r, emails=True):
    """Lansarea pentru pagina. emails=False (demo deschis, fara parola): fara lista fanilor, ramane doar numarul lor."""
    today, stats = date.today(), smartlink.stats(r)
    if not emails:
        r = {k: v for k, v in r.items() if k != "fans"}
    return {**r, "timeline": planner.timeline(r, today), "alerts": planner.alerts(r, today), "progress": planner.progress(r),
            "checklist": planner.checklist(r), "page": smartlink.page(r, today), "stats": stats}


def change_release(d):
    """O actiune din pagina Lansare. ValueError cu mesaj in romana daca valoarea e gresita, KeyError daca lipseste lansarea."""
    with rel_lock:
        rs, act = load_releases(), d["action"]
        if act == "new":
            rs.append({**planner.new_release(d["title"], d["date"], d.get("kind", "single")),
                       "id": max((x["id"] for x in rs), default=0) + 1})
        else:
            i = next((i for i, x in enumerate(rs) if x["id"] == d["id"]), None)
            if i is None:
                raise KeyError(d["id"])
            if act == "delete":
                rs.pop(i)
            elif act == "task":
                rs[i] = planner.complete(rs[i], d["task"], d.get("done") is True)
            elif act == "field":
                rs[i] = planner.set_field(rs[i], d["key"], d.get("value"))
                if "artist" in rs[i]["vault"] and not rs[i].get("slug"):   # adresa smart link-ului nu se mai schimba dupa ce e data
                    rs[i] = smartlink.reserve_slug(rs[i], [x.get("slug") for x in rs])
            else:
                raise ValueError("actiune necunoscuta")
        save_releases(rs)
        return rs


def read_tags(path):
    """Tagurile fisierului si coperta atasata, din antetul citit de ffmpeg (ca probe_video, fara ffprobe)."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", path], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=60).stderr
    head = err.split("Duration:", 1)[0]   # doar metadatele fisierului, nu si ale stream-urilor
    tags = {k.lower(): v.strip() for k, v in re.findall(r"^    (\w+)\s*: (.*)$", head, re.M)}
    c = re.search(r"Video: (\w+).*?, (\d{2,5})x(\d{2,5})\b.*\(attached pic\)", err)
    return {"tags": tags, "cover": {"width": int(c[2]), "height": int(c[3]), "format": "png" if c[1] == "png" else "jpg"} if c else None}


def auto_fields(meta, filename):
    """Campurile vault-ului pe care le stim din fisier: tagurile, apoi numele „Artist - Titlu”. Fara I/O."""
    t, stem = meta.get("tags", {}), os.path.splitext(os.path.basename(filename))[0]
    a, sep, b = stem.partition(" - ")
    f = {"title": t.get("title") or (b if sep else stem).strip(), "artist": t.get("artist") or t.get("album_artist") or (a.strip() if sep else None),
         "genre": t.get("genre"), "isrc": t.get("tsrc") or t.get("isrc"), "language": t.get("language"),
         "composers": [x.strip() for x in re.split(r"[,;/]", t.get("composer", "")) if x.strip()], "cover": meta.get("cover")}
    return {k: v for k, v in f.items() if v}


def update_release(rid, fn):
    with rel_lock:
        save_releases([fn(x) if x["id"] == rid else x for x in load_releases()])


def auto_release(path, name, day, kind):
    """Butonul „Porneste lansarea”: lansarea cu ce stim din fisier, apoi (in fundal) monitorul radio/TV si Studio.
    Fisierul de la path e al acestei functii: se sterge cand termina. Intoarce lansarile."""
    meta = read_tags(path)
    f = auto_fields(meta, name)
    with rel_lock:
        rs = load_releases()
        r = {**planner.new_release(f["title"], day, kind), "id": max((x["id"] for x in rs), default=0) + 1}
        done, skipped = [], []
        for k, v in f.items():
            try:
                r = planner.set_field(r, k, v)
                done.append(k)
            except ValueError as e:   # ex. ISRC gresit in tag, coperta prea mica: ramane de completat de mana
                skipped.append(f"{k}: {e}")
        if "artist" in r["vault"]:
            r = smartlink.reserve_slug(r, [x.get("slug") for x in rs])
        r["auto"] = {"done": done, "skipped": skipped, "studio": "asteapta"}
        rs.append(r)
        save_releases(rs)
    threading.Thread(target=auto_work, args=(r["id"], path, name, f.get("artist") or "", f["title"], meta["cover"], day), daemon=True).start()
    return rs


def auto_work(rid, path, name, artist, title, cover, day):
    def note(**k):
        update_release(rid, lambda x: {**x, "auto": {**x.get("auto", {}), **k}})
    try:
        with open(path, "rb") as fh:
            audio = fh.read()
        pic = b""
        if cover:
            out = path + "." + cover["format"]
            subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", path, "-an", "-frames:v", "1", "-c:v", "copy", out],
                           capture_output=True, timeout=60)
            if os.path.isfile(out):
                pic = open(out, "rb").read()
                os.remove(out)
        if artist:   # monitorul cere artist si titlu
            add_song(path, artist, title, "fisier: " + os.path.basename(name)[:120])
            note(monitor=True)
        with studio_lock:
            busy = studio_job["running"]
            if not busy:
                studio_job.update(running=True, url="lansare: " + title, ok=None, dir=None, log=[], since=time.time())
        if busy:
            return note(studio="ocupat")
        note(studio="lucreaza")
        clean = re.sub(r"[^\w .,&()'-]", "", f"{artist} - {title}" if artist else title).strip()[:80] or "piesa"
        upload = {"cover": pic, "name": clean, "ext": os.path.splitext(name)[1].lower(), "audio": audio}
        run_studio("", "", 3, date.fromisoformat(day).strftime("%d.%m"), upload)
        if studio_job["ok"] and studio_job["dir"]:
            sdir = studio_job["dir"]
            update_release(rid, lambda x: {**planner.complete(x, "assets"), "studio_dir": sdir,
                                           "auto": {**x.get("auto", {}), "studio": "gata"}})
            note(tiktok=release_to_tiktok(sdir))
        else:
            note(studio="eroare")
    except Exception as e:   # lansarea ramane; pe card apare ce nu a mers
        note(studio="eroare", error=str(e)[:200])
        raise
    finally:
        if os.path.exists(path):
            os.remove(path)


# ---------- TikTok: clipul UGC ajunge ciorna in inboxul artistului (Content Posting API, fara audit) ----------
TIKTOK = os.path.join(fp.HERE, "data", "tiktok.json")   # token-urile contului conectat: ca o parola, nu se serveste
TIKTOK_PENDING = {}                                      # state -> pending, cat dureaza login-ul
TIKTOK_CHUNK_MAX = 64 * 2**20                            # TikTok primeste o singura bucata de cel mult 64 MB


def tiktok_status():
    return {"configured": bool(os.environ.get("TIKTOK_CLIENT_KEY") and os.environ.get("TIKTOK_CLIENT_SECRET")),
            "connected": os.path.isfile(TIKTOK)}


def save_tiktok(tokens):
    with open(TIKTOK, "w", encoding="utf-8") as f:
        json.dump(tokens, f)
    try:
        os.chmod(TIKTOK, 0o600)
    except OSError:
        pass


def tiktok_http(method, url, body, headers):
    """-> (status, json sau {}). Separat ca testele sa-l poata inlocui."""
    req = urllib.request.Request(url, body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def tiktok_draft(path):
    """Urca clipul in inboxul TikTok al contului conectat; artistul il posteaza din aplicatie. -> publish_id."""
    with open(TIKTOK, encoding="utf-8") as f:
        tokens = json.load(f)
    token, fresh = oauth.access_token(tokens)
    if fresh is not tokens:
        save_tiktok(fresh)
    size = os.path.getsize(path)
    if size > TIKTOK_CHUNK_MAX:
        raise RuntimeError("clipul are peste 64 MB")
    auth = {"Authorization": "Bearer " + token}
    st, r = tiktok_http("POST", "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/",
                        json.dumps({"source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size,
                                                    "total_chunk_count": 1}}).encode(),
                        {**auth, "Content-Type": "application/json; charset=UTF-8"})
    data = r.get("data") or {}
    if st != 200 or not data.get("upload_url"):
        raise RuntimeError("TikTok a refuzat clipul: " + str((r.get("error") or {}).get("message") or f"HTTP {st}"))
    with open(path, "rb") as f:
        body = f.read()
    st, _ = tiktok_http("PUT", data["upload_url"], body,
                        {"Content-Type": "video/mp4", "Content-Length": str(size), "Content-Range": f"bytes 0-{size - 1}/{size}"})
    if st not in (200, 201):
        raise RuntimeError(f"TikTok nu a primit clipul (HTTP {st})")
    return data.get("publish_id")


def release_to_tiktok(studio_dir):
    """Starea pentru card: ciorna, neconectat sau eroarea, in romana."""
    if not os.path.isfile(TIKTOK):
        return "neconectat"
    clip = os.path.join(STUDIO_OUT, studio_dir, "ugc.mp4")
    if not os.path.isfile(clip):
        return "eroare: Studio nu a facut clipul ugc.mp4"
    try:
        tiktok_draft(clip)
        return "ciorna"
    except (RuntimeError, oauth.AuthError, OSError, urllib.error.URLError, ValueError) as e:
        return f"eroare: {e}"[:200]


def smart_page(r, src):
    """Pagina publica a lansarii (pre-save pana in Ziua Z, apoi ascultare)."""
    p, e = smartlink.page(r, date.today()), html.escape
    q = "&src=" + quote(src) if src else ""
    btns = "".join(f'<a class="b" href="/l/{p["slug"]}/go?p={b["platform"]}{q}">{e(b["label"])}</a>' for b in p["buttons"])
    when = {"soon": f"Apare pe {e(p['release_date'])}", "presave": f"Apare pe {e(p['release_date'])}. Salvează-o acum:",
            "live": "Ascultă acum:"}[p["mode"]]
    cover = f'<img src="{e(p["cover_url"])}" alt="Coperta">' if p["cover_url"] else ""
    prev = f'<audio controls src="{e(p["preview_url"])}"></audio>' if p["preview_url"] else ""
    form = ("""<form id="f"><input type="email" name="email" required placeholder="emailul tău" aria-label="Email">
<label><input type="checkbox" name="consent" required> Sunt de acord să primesc un email la lansare (GDPR)</label>
<button class="b">Anunță-mă</button><p id="m" role="status"></p></form>
<script>f.onsubmit=async e=>{e.preventDefault();const r=await fetch(location.pathname.replace(/[/]$/,"")+"/fan",{method:"POST",
headers:{"Content-Type":"application/json"},body:JSON.stringify({email:f.email.value,consent:f.consent.checked})});
m.textContent=r.ok?"Gata, te anunțăm la lansare.":"Verifică adresa și bifează acordul.";}</script>""" if p["collect_email"] else "")
    return f"""<!doctype html><html lang="ro"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(p["artist"] or "")} – {e(p["title"])}</title>
<style>body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#111;color:#eee;font:16px system-ui}}
main{{width:min(92vw,380px);text-align:center}}img{{width:100%;border-radius:8px}}h1{{margin:14px 0 2px}}
.b{{display:block;margin:10px 0;padding:14px;border:0;border-radius:8px;background:#e8b64c;color:#111;font:600 16px system-ui;text-decoration:none;width:100%;cursor:pointer}}
input[type=email]{{width:100%;box-sizing:border-box;padding:12px;margin-top:16px;border-radius:8px;border:0}}label{{display:block;margin-top:8px;font-size:14px}}audio{{width:100%;margin-top:10px}}</style>
<main>{cover}<h1>{e(p["title"])}</h1><p>{e(p["artist"] or "")}</p>{prev}<p>{when}</p>{btns}{form}</main></html>"""


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=os.path.join(fp.HERE, "static"), **k)

    def trusted(self):
        """Cine foloseste panoul: administratorul sau, in demo deschis (AMPRENTA_OPEN, jurizare), oricine are adresa.
        Stergerile si emailurile fanilor raman ale administratorului si in demo deschis: vezi admin()."""
        return self.admin() or bool(os.environ.get("AMPRENTA_OPEN"))

    def admin(self):
        """Laptopul (127.0.0.1), cine e conectat cu Google in panou (in modul Testing Google lasa sa se conecteze doar
        conturile de la Test users) sau, ca rezerva, cine stie parola AMPRENTA_ADMIN (HTTP Basic)."""
        if self.client_address[0] == "127.0.0.1" and not os.environ.get("AMPRENTA_ADMIN"):
            return True
        if google_login.SESSIONS.get(google_login.session_id(self.headers, PORT)):
            return True
        pw = os.environ.get("AMPRENTA_ADMIN")
        auth = self.headers.get("Authorization", "")
        if not pw or not auth.startswith("Basic "):
            return False
        try:
            given = base64.b64decode(auth[6:]).decode("utf-8").split(":", 1)[1]
        except (ValueError, IndexError):
            return False
        return hmac.compare_digest(given.encode(), pw.encode())

    def public(self):
        # ce merge fara parola si pe server: telefoanele, actualizarea aplicatiei, paginile de smart link ale fanilor
        p = urlparse(self.path).path
        return p in ("/api/listen", "/api/relay", "/api/relay/comments") or p.startswith("/l/") or p in ("/health", "/app/version", "/app/amprenta-live.apk")

    def gate(self):
        """Cu AMPRENTA_ADMIN setata, tot panoul cere parola. Intoarce True daca cererea a fost oprita."""
        if not os.environ.get("AMPRENTA_ADMIN") or self.public() or self.trusted():
            return False
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Amprenta", charset="UTF-8"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return True

    def need_admin(self):
        """Demo deschis: stergerile cer parola. Pagina arata mesajul si linkul /admin."""
        return self.send_json(403, {"error": "Ștergerea cere conectarea cu Google.", "login": "/login"})

    def send_json(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def scheme(self):
        """https in spatele proxy-ului Railway (X-Forwarded-Proto), http pe laptop."""
        return "https" if self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip() == "https" else "http"

    def redirect(self, to, cookie=None):
        self.send_response(302)
        self.send_header("Location", to)
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()

    def send_studio_file(self, rel):
        path = os.path.realpath(os.path.join(STUDIO_OUT, unquote(rel)))
        if os.path.commonpath([path, STUDIO_OUT]) != STUDIO_OUT or not os.path.isfile(path):  # nimic din afara output/
            return self.send_error(404)
        with open(path, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.gate():
            return
        u = urlparse(self.path)
        m = re.fullmatch(r"/fp/(\d+)\.png", u.path)
        if m:   # imaginea amprentei: intai din volum (piesele adaugate pe server), apoi din repo
            for d in (fp.FPDIR, fp.FPDIR_REPO):
                f = os.path.join(d, m.group(1) + ".png")
                if os.path.isfile(f):
                    body = open(f, "rb").read()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(body)))
                    # pagina redeseneaza piesele la cateva secunde: imaginea trebuie sa vina din cache, nu iar de la server
                    self.send_header("Cache-Control", "public, max-age=3600")
                    self.send_header("Last-Modified", self.date_time_string(int(os.path.getmtime(f))))
                    self.end_headers()
                    return self.wfile.write(body)
            return self.send_error(404)
        if u.path == "/health":   # verificarea de stare a Railway
            return self.send_json(200, {"ok": True})
        if u.path == "/api/relay":   # releul intreaba ce clip are de adus
            if not hmac.compare_digest(self.headers.get("X-Token", ""), TOKEN):
                return self.send_error(403, "cheie gresita")
            RELAY["seen"] = time.time()
            return self.send_json(200, {"url": RELAY["url"], "audio": RELAY["audio"], "comments": RELAY_FAN["url"]})
        if u.path == "/api/relay/status":   # pagina arata linkul YouTube in Studio doar cat releul e pornit
            return self.send_json(200, {"online": relay_online()})
        if u.path == "/login":
            try:
                return self.redirect(google_login.login_url(self.headers.get("Host", ""), PORT, self.scheme()))
            except ValueError as e:  # message has diacritics: show it on the page, not in the HTTP status line
                return self.redirect("/?error=" + quote(str(e)))
        if u.path == "/oauth2callback":
            to, cookie = google_login.finish_login({k: v[0] for k, v in parse_qs(u.query).items()}, PORT, self.scheme() == "https")
            if cookie:   # conectat cu Google = administrator: serverul ia cu login-ul lui detaliile clipurilor YouTube
                save_yt_login(google_login.SESSIONS.get(cookie.split("=", 1)[1].split(";", 1)[0]))
            return self.redirect(to, cookie)
        if u.path == "/api/tiktok":
            return self.send_json(200, tiktok_status())
        if u.path in ("/tiktok/login", "/tiktok/callback", "/tiktok/logout"):
            if not self.admin():   # contul TikTok al serverului: doar administratorul il leaga
                return self.need_admin()
            if u.path == "/tiktok/logout":
                if os.path.isfile(TIKTOK):
                    os.remove(TIKTOK)
                return self.redirect("/#lansare")
            try:
                if u.path == "/tiktok/login":
                    url, pending = oauth.start("tiktok", f"{self.scheme()}://{self.headers.get('Host', '')}/tiktok/callback")
                    now = time.time()
                    for k in [k for k, p in TIKTOK_PENDING.items() if now - p["created"] > oauth.PENDING_SEC]:
                        TIKTOK_PENDING.pop(k, None)
                    TIKTOK_PENDING[pending["state"]] = pending
                    return self.redirect(url)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                save_tiktok(oauth.finish(TIKTOK_PENDING.pop(q.get("state", ""), None), q))
                return self.redirect("/#lansare")
            except oauth.AuthError as e:   # mesaj in romana, cu diacritice: in adresa, nu in linia de status HTTP
                return self.redirect("/?tiktok_error=" + quote(str(e)) + "#lansare")
        if u.path == "/logout":
            return self.redirect("/", google_login.logout(self.headers, PORT))
        if u.path == "/api/me":
            code, me = google_login.me(self.headers, PORT)
            if not me.get("logged_in") and not me.get("error"):   # vizitator nelogat: clipurile canalului din login-ul serverului
                try:
                    ch = server_videos()
                    if ch and ch.get("videos"):
                        code, me = 200, {**me, **ch, "from_server": True}
                except Exception as e:   # login-ul serverului expirat: tabloul ramane pe piesa demo
                    print("canalul serverului:", e, flush=True)
            return self.send_json(code, me)
        if u.path == "/api/studio":
            return self.send_json(200, studio_state())
        if u.path == "/api/video":
            vid = parse_qs(u.query).get("id", [""])[0]
            if not re.fullmatch(r"[\w-]{11}", vid):
                return self.send_error(422)
            try:
                token = session_token(self.headers)   # cine e logat cu Google isi vede si clipurile private/nelistate
                return self.send_json(200, yt_api_info(vid, token=token) if token else video_stats(vid))
            except Exception as e:   # video privat, sters, retea
                return self.send_json(502, {"error": str(e)[:300]})
        if u.path == "/api/releases" and self.trusted():   # emailurile fanilor doar pentru administrator
            return self.send_json(200, [release_view(r, self.admin()) for r in load_releases()])
        if u.path == "/admin":   # administratorul se conecteaza cu Google, nu cu parola
            return self.redirect("/" if self.admin() else "/login")
        if u.path.startswith("/l/"):
            return self.smart_link(u)
        if u.path == "/api/fanpulse" and self.trusted():
            url = parse_qs(u.query).get("url", [""])[0].strip()
            if not YT.match(url):
                return self.send_error(422)
            with fan_lock:   # o analiza odata; pagina urmareste progresul la /api/fanpulse/status
                if fan_job["running"]:
                    return self.send_json(409, fan_state())
                fan_job.update(running=True, url=url, msg="Pornesc", pct=2, total=None, yt_total=None, result=None, error=None, since=time.time())
            threading.Thread(target=run_fan, args=(url,), daemon=True).start()
            return self.send_json(202, fan_state())
        if u.path == "/api/fanpulse/status" and self.trusted():
            return self.send_json(200, fan_state())
        if u.path == "/studio-editor/endcard.js":   # editorul cartonasului sta in studio/editor/, langa codul Studio
            body = open(os.path.join(STUDIO, "editor", "endcard.js"), "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if u.path == "/api/ytinfo":
            url = parse_qs(u.query).get("url", [""])[0].strip()
            if not YT.match(url):
                return self.send_error(422)
            try:
                return self.send_json(200, yt_info(url))
            except Exception as e:  # video privat, sters, retea
                return self.send_json(502, {"error": str(e)[:300]})
        if u.path.startswith("/studio/"):
            return self.send_studio_file(u.path[len("/studio/"):])
        if self.path.startswith("/api/fisa?"):
            q = parse_qs(urlparse(self.path).query)
            try:
                loc, a, b = q["loc"][0].strip(), float(q["from"][0]), float(q["to"][0])
                fmt = q.get("format", ["html"])[0]
                assert 0 < len(loc) <= 60 and 0 < b - a <= 366 * 86400 and fmt in ("html", "csv")
            except (KeyError, ValueError, AssertionError):
                return self.send_error(400, "loc, from si to (secunde epoch), format=html|csv")
            body = location_sheet(loc, a, b, fmt).encode("utf-8")
            self.send_response(200)
            if fmt == "csv":
                safe = re.sub(r"[^A-Za-z0-9_-]+", "-", loc).strip("-") or "locatie"
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="fisa-{safe}-{time.strftime("%Y%m%d", time.localtime(a))}.csv"')
            else:
                self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if self.path.startswith("/api/export?"):
            q = parse_qs(urlparse(self.path).query)
            try:
                a, b = float(q["from"][0]), float(q["to"][0])
                kind = q.get("kind", ["rezumat"])[0]
                sid = int(q["id"][0]) if "id" in q else None
                assert 0 < b - a <= 366 * 86400 and kind in ("rezumat", "difuzari")
            except (KeyError, ValueError, AssertionError):
                return self.send_error(400, "from si to (secunde epoch), kind=rezumat|difuzari, id optional")
            body = report_csv(a, b, kind, sid).encode("utf-8")
            name = f"amprenta-{kind}-{time.strftime('%Y%m%d', time.localtime(a))}-{time.strftime('%Y%m%d', time.localtime(b))}.csv"
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if self.path in ("/app/version", "/app/amprenta-live.apk"):   # actualizarea aplicatiei de telefon
            f = os.path.join(APP_DIR, "version.json" if self.path.endswith("version") else "amprenta-live.apk")
            if not os.path.exists(f):
                return self.send_error(404, "construieste intai aplicatia: android/build.ps1")
            body = open(f, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "application/json" if f.endswith(".json") else "application/vnd.android.package-archive")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(body)
        if self.path.startswith("/api/state") or self.path.startswith("/api/song?"):
            if self.path.startswith("/api/song?"):
                q = parse_qs(urlparse(self.path).query)
                try:
                    sid, a, b = int(q["id"][0]), float(q["from"][0]), float(q["to"][0])
                    assert 0 < b - a <= 366 * 86400
                except (KeyError, ValueError, AssertionError):
                    return self.send_error(400, "id, from si to (secunde epoch) sunt obligatorii")
                body = json.dumps(song_stats(sid, a, b)).encode()
            else:
                body = json.dumps(state()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            super().do_GET()

    def do_POST(self):
        if self.gate():
            return
        if self.path.startswith("/api/listen?"):
            return self.listen_phone()
        if urlparse(self.path).path == "/api/relay":
            return self.relay_upload()
        if urlparse(self.path).path == "/api/relay/comments":
            return self.relay_comments_upload()
        if urlparse(self.path).path == "/api/heat":   # zonele fierbinti din audio, cand YouTube nu le da
            if not self.trusted():
                self.close_connection = True
                return self.send_error(403, "doar din panou")
            return self.heat_upload()
        if urlparse(self.path).path == "/api/studio/video":   # videoclipul, ca fisier brut (poate avea GB): nu in JSON
            if not self.trusted():
                self.close_connection = True
                return self.send_error(403, "doar de pe laptop")
            return self.studio_video_upload()
        if self.path.startswith("/l/") and self.path.endswith("/fan"):   # formularul public al smart link-ului
            return self.smart_fan(self.path[3:-4])
        # doar JSON: un site strain nu poate trimite application/json fara preflight, pe care nu il aprobam
        if not self.trusted():   # doar laptopul (sau, pe server, administratorul) adauga, sterge si porneste Studio
            return self.send_error(403, "doar de pe laptop")
        if self.path not in ("/api/songs", "/api/studio", "/api/songs/delete", "/api/teaser", "/api/releases", "/api/releases/auto", "/api/releases/tiktok") or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.send_error(400)
        if self.path == "/api/studio":
            return self.start_studio()
        if self.path == "/api/teaser":
            return self.export_teaser()
        if self.path == "/api/releases/tiktok":   # retrimite clipul lansarii, ex. dupa ce s-a conectat TikTok
            if not self.admin():
                return self.need_admin()
            try:
                rid = int(json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)))["id"])
            except (ValueError, KeyError, TypeError):
                return self.send_error(400)
            r = next((x for x in load_releases() if x["id"] == rid), None)
            if not r or not r.get("studio_dir"):
                return self.send_json(422, {"error": "Lansarea nu are încă clipuri Studio."})
            res = release_to_tiktok(r["studio_dir"])
            update_release(rid, lambda x: {**x, "auto": {**x.get("auto", {}), "tiktok": res}})
            return self.send_json(200, [release_view(x, True) for x in load_releases()])
        if self.path == "/api/releases/auto":
            try:
                d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 60_000_000)))
                name = os.path.basename(str(d.get("audio_name", "")))[:120]
                audio = data_url(d.get("audio"), None, 40)   # piesa, max 40 MB
                day, kind = str(d["date"]), str(d.get("kind", "single"))
            except (ValueError, KeyError, AttributeError, TypeError, binascii.Error):
                return self.send_error(400)
            ext = os.path.splitext(name)[1].lower()
            if not audio or ext not in AUDIO_EXT:
                return self.send_json(422, {"error": "Alege piesa: MP3, WAV, M4A, FLAC sau OGG, max 40 MB."})
            fd, path = tempfile.mkstemp(suffix=ext, dir=os.path.join(fp.HERE, "data"))
            with os.fdopen(fd, "wb") as f:
                f.write(audio)
            try:
                rs = auto_release(path, name, day, kind)
            except Exception as e:   # pana porneste firul din fundal, fisierul e al nostru
                os.remove(path)
                if not isinstance(e, ValueError):
                    raise
                return self.send_json(422, {"error": str(e)})   # data sau tipul gresit: mesajul planificatorului
            return self.send_json(200, [release_view(r, self.admin()) for r in rs])
        if self.path == "/api/releases":
            try:
                d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 65536)))
                if d.get("action") == "delete" and not self.admin():   # lansarea are emailurile fanilor
                    return self.need_admin()
                rs = change_release(d)
            except ValueError as e:   # mesajul planificatorului, in romana, pentru pagina
                return self.send_json(422, {"error": str(e)})
            except (KeyError, TypeError, AttributeError):
                return self.send_error(400)
            return self.send_json(200, [release_view(r, self.admin()) for r in rs])
        if self.path == "/api/songs/delete":
            if not self.admin():
                return self.need_admin()
            try:
                sid = int(json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)))["id"])
            except (ValueError, KeyError, TypeError):
                return self.send_error(400)
            return self.send_json(200, {"deleted": sid}) if delete_song(sid) else self.send_error(404)
        try:
            d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 60_000_000)))
            artist, title = (str(d.get(k, "")).strip() for k in ("artist", "title"))
            name = os.path.basename(str(d.get("audio_name", "")))[:120]
            audio = data_url(d.get("audio"), None, 40)   # piesa urcata de pe calculator, max 40 MB
        except (ValueError, AttributeError, TypeError, binascii.Error):
            return self.send_error(400)
        if not (0 < len(artist) <= 120 and 0 < len(title) <= 120):
            return self.send_error(422, "Artist si titlu sunt obligatorii")
        url = str(d.get("url", "")).strip()
        if not audio and url:   # YouTube blocheaza serverul: linkul merge doar prin releul de pe laptop
            if not YT.match(url):
                return self.send_error(422, "Am nevoie de un link youtube.com/watch?v=... sau youtu.be/...")
            if not relay_online():
                return self.send_error(422, "Linkul YouTube merge doar cand releul e pornit; altfel incarca fisierul piesei")
            threading.Thread(target=add_song_relay, args=(url, artist, title), daemon=True).start()
            self.send_response(202)
            return self.end_headers()
        ext = os.path.splitext(name)[1].lower()
        if not audio or ext not in AUDIO_EXT:
            return self.send_error(422, "Incarca piesa: MP3, WAV, M4A, FLAC sau OGG, plus artist si titlu")
        fd, path = tempfile.mkstemp(suffix=ext, dir=os.path.join(fp.HERE, "data"))
        with os.fdopen(fd, "wb") as f:
            f.write(audio)
        def run():   # dupa amprentare audio-ul nu ramane pe disc
            try:
                add_song(path, artist, title, "fisier: " + name)
            finally:
                os.remove(path)
        threading.Thread(target=run, daemon=True).start()
        self.send_response(202)
        self.end_headers()

    def smart_link(self, u):
        rest = u.path[3:].rstrip("/")
        slug, go = (rest[:-3], True) if rest.endswith("/go") else (rest, False)
        r = next((x for x in load_releases() if x.get("slug") == slug), None)
        if not r:
            return self.send_error(404)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        src = re.sub(r"[^\w.-]", "", q.get("src", ""))[:30] or None
        if go:
            btn = next((b for b in smartlink.page(r, date.today())["buttons"] if b["platform"] == q.get("p")), None)
            if not btn:
                return self.send_error(404)
            with rel_lock:
                rs = load_releases()
                rs = [smartlink.track_click(x, btn["platform"], source=src) if x.get("slug") == slug else x for x in rs]
                save_releases(rs)
            return self.redirect(btn["url"])
        body = smart_page(r, src).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def smart_fan(self, slug):
        try:
            d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 2048)))
            with rel_lock:
                rs = load_releases()
                if not any(x.get("slug") == slug for x in rs):
                    return self.send_error(404)
                rs = [smartlink.add_fan(x, d.get("email", ""), d.get("consent"), date.today()) if x.get("slug") == slug else x for x in rs]
                save_releases(rs)
        except (ValueError, AttributeError):
            return self.send_error(422)
        self.send_response(204)
        self.end_headers()

    def start_studio(self):
        try:
            d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 60_000_000)))
            url, start = str(d.get("url", "")).strip(), str(d.get("start", "")).strip()
            upload = None
            if d.get("audio") or d.get("cover") or d.get("video"):
                upload = {"cover": data_url(d.get("cover"), (b"\xff\xd8", b"\x89PNG"), 10)}
            if d.get("video"):
                v = UPLOADS.get(str(d["video"]))
                if not v or not os.path.isfile(v["path"]):
                    return self.send_error(422, "videoclipul urcat nu mai exista; incarca-l din nou")
                upload.update(video=v["path"], video_name=v["name"],
                              name=re.sub(r"[^\w .,&()'-]", "", os.path.splitext(v["name"])[0]).strip()[:80] or "piesa")
            if d.get("audio"):
                name = re.sub(r"[^\w .,&()'-]", "", os.path.splitext(str(d.get("audio_name", "")))[0]).strip()[:80] or "piesa"
                ext = os.path.splitext(str(d.get("audio_name", "")))[1].lower()
                if ext not in AUDIO_EXT:
                    return self.send_error(422, "piesa trebuie sa fie MP3, WAV, M4A, FLAC sau OGG")
                upload.update(name=name, ext=ext, audio=data_url(d["audio"], None, 40))
            momente = int(d.get("momente") or 3)
            data = str(d.get("data", "")).strip()
            greutati = [float(w) for w in d["greutati"]] if d.get("greutati") else None  # energie, lovituri, repetare
            variante = d.get("variante", True) is not False   # implicit da; pagina trimite false cand bifa e scoasa
        except (ValueError, AttributeError, TypeError, binascii.Error):
            return self.send_error(400)
        has_file = bool(upload and (upload.get("audio") or upload.get("video")))
        if not has_file and url and not relay_online():   # YouTube blocheaza serverul: linkul merge doar prin releu
            return self.send_error(422, "Linkul YouTube merge doar cand releul e pornit; incarca videoclipul sau piesa")
        if not (has_file or YT.match(url)) or (start and not START.match(start)) \
                or not 1 <= momente <= 5 or not DATE.match(data) \
                or (greutati and (len(greutati) != 3 or not all(0 <= w <= 1 for w in greutati) or sum(greutati) <= 0)):
            return self.send_error(422, "Incarca videoclipul sau piesa (sau un link YouTube cu releul pornit); inceputul refrenului ca 1:43 sau 103")
        with studio_lock:  # Studio lucreaza in input/ si output/, deci o singura piesa odata
            if studio_job["running"]:
                return self.send_error(409, "Studio lucreaza deja la o piesa")
            studio_job.update(running=True, url="fisier: " + upload["name"] if has_file else url, ok=None, dir=None, log=[], since=time.time())
        if upload and (upload.get("audio") or upload.get("video")):
            url = ""   # piesa urcata are prioritate fata de link
            if upload.get("video"):
                UPLOADS.pop(str(d["video"]), None)   # clipul e luat de Studio: nu se mai poate folosi a doua oara
        threading.Thread(target=run_studio, args=(url, start, momente, data, upload, greutati, variante), daemon=True).start()
        self.send_response(202)
        self.end_headers()

    def export_teaser(self):
        """Primeste cartonasul desenat in browser (PNG 1080x1920 + JSON-ul lui) si lipeste PNG-ul peste teaser_base.mp4."""
        try:
            d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 12_000_000)))
            folder = os.path.realpath(os.path.join(STUDIO_OUT, str(d["dir"])))
            head, b64 = str(d["png"]).split(",", 1)
            png = base64.b64decode(b64, validate=True)
            card = json.dumps(d["card"], ensure_ascii=False)
        except (ValueError, KeyError, TypeError, binascii.Error):
            return self.send_error(400)
        if (os.path.dirname(folder) != STUDIO_OUT or head != "data:image/png;base64" or not png.startswith(b"\x89PNG")
                or not os.path.isfile(os.path.join(folder, "teaser_base.mp4")) or len(card) > 200_000):
            return self.send_error(422, "teaser necunoscut sau PNG invalid")
        with studio_lock:  # nu in timp ce Studio rescrie folderul piesei
            if studio_job["running"]:
                return self.send_error(409, "Studio lucreaza; incearca dupa ce termina")
        with open(os.path.join(folder, "card.png"), "wb") as f:
            f.write(png)
        start = json.loads(open(os.path.join(folder, "endcard.json"), encoding="utf-8").read()).get("start", 15)
        with open(os.path.join(folder, "endcard.json"), "w", encoding="utf-8") as f:  # pentru reeditare
            f.write(json.dumps({**json.loads(card), "start": start}, ensure_ascii=False, indent=1))
        p = subprocess.run([sys.executable, "teaser.py", folder, os.path.join(folder, "card.png")], cwd=STUDIO, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=300, env={**os.environ, "PYTHONUTF8": "1"})
        if p.returncode:
            return self.send_json(500, {"error": (p.stderr.strip().splitlines() or ["eroare"])[-1][:300]})
        rel = os.path.basename(folder)
        self.send_json(200, {"url": f"/studio/{quote(rel)}/teaser.mp4?t={int(time.time())}"})

    def studio_video_upload(self):
        """Videoclipul piesei, urcat din pagina ca fisier brut (?name=Artist - Titlu.mkv). Content-Type
        application/octet-stream: un site strain nu il poate trimite fara preflight. Raspunde cu id-ul pentru /api/studio."""
        self.close_connection = True   # la refuz nu citim corpul (poate avea GB)
        name = os.path.basename(parse_qs(urlparse(self.path).query).get("name", [""])[0]).strip()[:160]
        n = int(self.headers.get("Content-Length") or 0)
        if self.headers.get("Content-Type", "").split(";")[0] != "application/octet-stream":
            return self.send_error(400)
        if not name.lower().endswith(VIDEO_EXT):
            return self.send_json(415, {"error": "Formatul clipului nu e acceptat. Merg: " + ", ".join(e[1:].upper() for e in VIDEO_EXT) + "."})
        if not 0 < n <= VIDEO_MAX:
            return self.send_json(413, {"error": f"Clipul are cel mult {VIDEO_MAX // 2**30} GB."})
        clean_uploads()
        uid = secrets.token_hex(8)
        path = os.path.join(upload_dir(), uid + os.path.splitext(name)[1].lower())
        try:
            with open(path + ".part", "wb") as f:
                left = n
                while left:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        raise OSError("conexiunea s-a intrerupt")
                    f.write(chunk)
                    left -= len(chunk)
            os.replace(path + ".part", path)
        except OSError as e:
            if os.path.exists(path + ".part"):
                os.remove(path + ".part")
            return self.send_json(400, {"error": f"Incarcarea s-a intrerupt: {e}"})
        UPLOADS[uid] = {"path": path, "name": name, "t": time.time()}
        self.close_connection = False
        self.send_json(200, {"id": uid, "mb": round(n / 2**20, 1)})

    def heat_upload(self):
        """Piesa sau videoclipul de pe calculator (?name=, corp brut) -> curba de energie si hook-ul, ca "Cele mai
        redate" de pe YouTube. Fisierul se sterge imediat dupa analiza."""
        self.close_connection = True   # la refuz nu citim corpul (poate avea GB)
        name = os.path.basename(parse_qs(urlparse(self.path).query).get("name", [""])[0]).strip()[:160]
        n = int(self.headers.get("Content-Length") or 0)
        ok_type = name.lower().endswith(AUDIO_EXT + VIDEO_EXT) and 0 < n <= VIDEO_MAX
        if not ok_type and 0 < n <= 1 << 20:   # corp mic refuzat: il citim, ca browserul sa primeasca raspunsul curat
            self.rfile.read(n)
        if self.headers.get("Content-Type", "").split(";")[0] != "application/octet-stream":
            return self.send_error(400)
        if not name.lower().endswith(AUDIO_EXT + VIDEO_EXT):
            return self.send_json(415, {"error": "Merge o piesă (MP3, WAV, M4A, FLAC, OGG) sau un videoclip."})
        if not 0 < n <= VIDEO_MAX:
            return self.send_json(413, {"error": f"Fișierul are cel mult {VIDEO_MAX // 2**30} GB."})
        with tempfile.TemporaryDirectory() as d:
            src, wav = os.path.join(d, "in" + os.path.splitext(name)[1].lower()), os.path.join(d, "a.wav")
            try:
                with open(src, "wb") as f:
                    left = n
                    while left:
                        chunk = self.rfile.read(min(left, 1 << 20))
                        if not chunk:
                            raise OSError("conexiunea s-a intrerupt")
                        f.write(chunk)
                        left -= len(chunk)
            except OSError as e:
                return self.send_json(400, {"error": f"Încărcarea s-a întrerupt: {e}"})
            self.close_connection = False
            try:   # doar sunetul, mono, cel mult 15 minute: analiza nu are nevoie de mai mult
                subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-threads", "2", "-i", src,
                                "-vn", "-ac", "1", "-ar", "22050", "-t", "900", wav], check=True, capture_output=True, timeout=600)
                os.remove(src)
                code = os.path.join(ROOT, "studio")   # scriptul sta langa cod, nu in folderul de lucru al Studio
                p = subprocess.run([sys.executable, "-B", "heat.py", wav], cwd=code, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=600,
                                   env={**os.environ, "OMP_NUM_THREADS": "4", "NUMBA_NUM_THREADS": "4"})
                if p.returncode:
                    raise RuntimeError((p.stderr.strip().splitlines() or ["analiza a esuat"])[-1][:200])
                return self.send_json(200, json.loads(p.stdout))
            except subprocess.CalledProcessError:
                return self.send_json(422, {"error": "Fișierul nu are sunet sau ffmpeg nu îl poate citi."})
            except (RuntimeError, subprocess.TimeoutExpired, ValueError) as e:
                return self.send_json(500, {"error": f"Analiza nu a mers: {e}"})

    def relay_comments_upload(self):
        """Releul trimite comentariile cerute pentru Fan Pulse (JSON, forma yt-dlp) sau ?fail=motiv."""
        q = parse_qs(urlparse(self.path).query)
        n = int(self.headers.get("Content-Length") or 0)
        self.close_connection = True
        if not hmac.compare_digest(self.headers.get("X-Token", ""), TOKEN):
            return self.send_error(403, "cheie gresita")
        if not RELAY_FAN["url"]:
            return self.send_error(409, "niciun clip cerut")
        if q.get("fail"):
            RELAY_FAN["err"] = q["fail"][0][:300]
            return self.send_json(200, {"ok": False})
        if not 0 < n <= 64 * 2**20:
            return self.send_error(400, "comentariile: JSON de cel mult 64 MB")
        try:
            info = json.loads(self.rfile.read(n))
            if not isinstance(info, dict) or not isinstance(info.get("comments"), list):
                raise ValueError
        except ValueError:
            return self.send_error(400, "JSON cu lista comments")
        RELAY_FAN["info"] = info
        self.close_connection = False
        self.send_json(200, {"ok": True})

    def relay_upload(self):
        """Releul urca un fisier al clipului cerut (?name=, corpul = fisierul), cu cheia in X-Token.
        ?done=1 pe ultimul fisier porneste Studio; ?fail=motiv anunta ca descarcarea nu a mers."""
        q = parse_qs(urlparse(self.path).query)
        n = int(self.headers.get("Content-Length") or 0)
        self.close_connection = True   # la refuz nu citim corpul (poate avea sute de MB)
        if not hmac.compare_digest(self.headers.get("X-Token", ""), TOKEN):
            return self.send_error(403, "cheie gresita")
        if not RELAY["url"]:
            return self.send_error(409, "niciun clip cerut")
        if q.get("fail"):
            RELAY["err"] = q["fail"][0][:300]
            return self.send_json(200, {"ok": False})
        name = re.sub(r"[^\w .,&()'｜-]", "", os.path.basename(q.get("name", [""])[0])).strip()[:120]
        if not name.lower().endswith(MEDIA_EXT) or not 0 < n <= RELAY_MAX:
            return self.send_error(400, "name cu extensie audio/video si cel mult 400 MB")
        inp = RELAY["dir"] or os.path.join(STUDIO, "input")   # dir: audio pentru amprenta, nu pentru Studio
        fd, tmp = tempfile.mkstemp(suffix=".part", dir=inp)
        try:
            with os.fdopen(fd, "wb") as f:
                left = n
                while left:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        raise OSError("conexiunea s-a intrerupt")
                    f.write(chunk)
                    left -= len(chunk)
            os.replace(tmp, os.path.join(inp, name))
        except OSError as e:
            if os.path.exists(tmp):
                os.remove(tmp)
            return self.send_error(400, str(e))
        if not RELAY["dir"]:
            studio_job["log"].append(time.strftime("%H:%M:%S ") + f"releu: am primit {name} ({n / 2**20:.1f} MiB)")
        if q.get("done"):
            RELAY["done"] = True
        self.close_connection = False
        self.send_json(200, {"ok": True})

    def listen_phone(self):
        """Mostra de la telefon (WAV, 10-15 s), cu locul in ?loc= si cheia in X-Token. Raspunde cu piesa recunoscuta."""
        loc = parse_qs(urlparse(self.path).query).get("loc", [""])[0].strip()
        n = int(self.headers.get("Content-Length") or 0)
        if not (0 < len(loc) <= 60) or not (8000 < n <= 4_000_000):
            self.close_connection = True
            return self.send_error(400, "loc si 8 KB - 4 MB de audio WAV")
        data = self.rfile.read(n)   # citit inainte de raspuns: altfel Windows rupe conexiunea si telefonul nu vede 403
        if not hmac.compare_digest(self.headers.get("X-Token", ""), TOKEN):
            return self.send_error(403, "cheie gresita")
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(data)
        os.makedirs(os.path.join(fp.HERE, "data"), exist_ok=True)   # lipseste intr-un repo proaspat clonat
        with open(os.path.join(fp.HERE, "data", "ultima_mostra_telefon.wav"), "wb") as g:   # pentru depanare, doar ultima
            g.write(data)
        st, t0 = {"name": f"{loc} · Live", "url": "telefon"}, time.time()
        try:
            y = fp.decode(f.name)
            r = MON.check(st, t0, y)
            song = MON.c.execute("SELECT artist,title FROM songs WHERE id=?", (r["song_id"],)).fetchone() if r and r["song_id"] else None
            out = {"ok": True, "seconds": round(y.size / fp.SR, 1),
                   "song": dict(zip(("artist", "title"), song)) if song else None,
                   "score": r["score"] if song else None, "offset_s": r.get("offset_s") if song else None}
        except Exception as e:
            MON.fail(st, t0, e)
            out = {"ok": False, "error": str(e)[:200]}
        finally:
            os.unlink(f.name)
        body = json.dumps(out, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def adb_reverse():
    """Telefonul legat prin cablu ajunge la laptop pe http://127.0.0.1:<port>. Restartul telefonului sau scoaterea
    cablului sterg legatura, asa ca o refac la 30 s (fara efect daca nu e adb sau telefon)."""
    while True:
        try:
            subprocess.run(["adb", "reverse", f"tcp:{PORT}", f"tcp:{PORT}"], capture_output=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            return
        time.sleep(30)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="0 = toate posturile")
    ap.add_argument("--no-tv", action="store_true", help="fara canalele TV din tv.json")
    ap.add_argument("--parallel", type=int, default=150, help="capturi simultane")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8040)))   # PORT il da Railway
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"), help="0.0.0.0 ca telefonul din aceeasi retea sa poata trimite mostre")
    args = ap.parse_args()
    global MON, TOKEN, PORT
    PORT = args.port
    # cheia pe care o introduci in aplicatia de telefon; fixa daca e setata AMPRENTA_TOKEN, altfel noua la fiecare pornire
    TOKEN = os.environ.get("AMPRENTA_TOKEN") or secrets.token_hex(3)
    m = MON = Monitor(parallel=args.parallel)
    sts = stations(args.refresh, args.limit)
    if not m.idx:
        print("Atentie: baza de amprente e goala, ruleaza intai fp.py add ...")
    m.listen_all(sts, args.parallel)
    tv = [] if args.no_tv else tv_channels()
    for st in tv:
        threading.Thread(target=m.listen_tv, args=(st,), daemon=True).start()
    print(f"{len(sts)} posturi radio si {len(tv)} canale TV monitorizate, cate 10 s pe rand, maximum {args.parallel} capturi odata. Dashboard: http://localhost:{args.port}")
    threading.Thread(target=adb_reverse, daemon=True).start()
    threading.Thread(target=link_youtube, daemon=True).start()
    print(f"Telefon: adresa http://<IP-ul laptopului>:{args.port}, cheia {TOKEN}" + ("" if args.host != "127.0.0.1" else " (porneste cu --host 0.0.0.0 ca sa fie vizibil in retea)"))
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
