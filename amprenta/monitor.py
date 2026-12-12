"""Monitorizare radio: fiecare post e ascultat 10 s la fiecare 30 s, mostra se amprenteaza si se cauta in baza.
Porneste si dashboard-ul pe http://localhost:8040.

Uz:
  python monitor.py                  # toate posturile RO, maximum 150 de capturi simultane
  python monitor.py --limit 60       # doar primele 60 dupa popularitate
  python monitor.py --refresh        # reia lista de posturi de pe radio-browser.info
"""
from collections import Counter
from urllib.parse import urlparse, parse_qs
import argparse, json, os, random, re, subprocess, sys, threading, time, urllib.request
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import fp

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
        # cate capturi ffmpeg ruleaza odata; peste ~150 laptopul si reteaua incep sa piarda conexiuni
        self.slots = threading.Semaphore(parallel)
        self.c = fp.db()
        self.lock = threading.Lock()
        self.idx = fp.load_index(self.c)
        self.last = {}   # (post, piesa) -> ultima detectie
        threading.Thread(target=self.reload, daemon=True).start()

    def reload(self):
        """Piesele adaugate cu fp.py add cat timp merge monitorul intra in cautare in cel mult 30 s."""
        n = None
        while True:
            with self.lock:
                m = self.c.execute("SELECT count(*) FROM songs").fetchone()[0]
                if m != n:
                    self.idx, n = fp.load_index(self.c), m
            time.sleep(self.every)

    def write(self, sql, args):
        with self.lock:
            self.c.execute(sql, args)
            self.c.commit()

    def listen(self, st):
        time.sleep(random.uniform(0, self.every))   # posturile nu pornesc toate odata
        while True:
            t0 = time.time()
            try:
                with self.slots:   # conectarea la un stream dureaza pana la ~30 s, de aici marja
                    y = fp.decode(st["url"], self.window, timeout=self.window + 35)
                if y.size < fp.SR * self.window * 0.8:
                    raise RuntimeError(f"doar {y.size / fp.SR:.1f} s audio")
                hs, _, _ = fp.fingerprint(y)
                r = fp.match(hs, self.idx)
                note = "liniste/vorba" if not hs else ""
                if r and r["song_id"]:
                    key = (st["name"], r["song_id"])
                    if t0 - self.last.get(key, 0) > SAME_AIRING_S:
                        self.write("INSERT INTO detections VALUES(?,?,?,?,?)",
                                   (t0, st["name"], r["song_id"], r["score"], r["offset_s"]))
                    self.last[key] = t0
                    note = f"piesa #{r['song_id']} scor {r['score']}"
                self.write("INSERT OR REPLACE INTO station_status VALUES(?,?,?,?,?)", (st["name"], st["url"], t0, 1, note))
            except Exception as e:
                self.write("INSERT OR REPLACE INTO station_status VALUES(?,?,?,?,?)", (st["name"], st["url"], t0, 0, str(e)[:120]))
            time.sleep(max(1, self.every - (time.time() - t0)))


def state():
    c = fp.db()
    songs = [dict(zip(("id", "artist", "title", "seconds"), r)) for r in c.execute("SELECT id,artist,title,seconds FROM songs")]
    for s in songs:
        s["plays"], s["stations"] = c.execute(
            "SELECT count(*), count(DISTINCT station) FROM detections WHERE song_id=?", (s["id"],)).fetchone()
    det = [dict(zip(("ts", "station", "song_id", "score", "offset_s"), r))
           for r in c.execute("SELECT * FROM detections WHERE ts > ? ORDER BY ts DESC LIMIT 500", (time.time() - 7200,))]
    sts = [dict(zip(("name", "url", "ts", "ok", "note"), r))
           for r in c.execute("SELECT * FROM station_status ORDER BY station")]
    return {"now": time.time(), "songs": songs, "detections": det, "stations": sts, "jobs": list(JOBS.values())}


def song_stats(song_id, t_from, t_to):
    """Statistici pentru o piesa intr-o perioada: posturi descrescator, serie in timp, trend fata de perioada anterioara."""
    from datetime import datetime
    c = fp.db()
    span = t_to - t_from
    rows = c.execute("SELECT ts, station FROM detections WHERE song_id=? AND ts>=? AND ts<?", (song_id, t_from, t_to)).fetchall()
    prev = c.execute("SELECT station, count(*) FROM detections WHERE song_id=? AND ts>=? AND ts<? GROUP BY station",
                     (song_id, t_from - span, t_from)).fetchall()
    prev_by = dict(prev)
    prev_total = sum(prev_by.values())
    by = Counter(st for _, st in rows)
    stations = [{"station": st, "plays": n, "prev": prev_by.get(st, 0)} for st, n in by.most_common()]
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
    for ts, _ in rows:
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
            "trend": trend, "bucket": "ora" if hourly else "zi", "series": series, "stations": stations}


JOBS = {}   # piese in curs de amprentare, pornite din interfata
YT = re.compile(r"^https://(www\.|m\.)?(youtube\.com/watch\?v=|youtu\.be/)[\w-]{11}([&?][\w=&%.-]*)?$")


def add_song(url, artist, title):
    key = str(time.time())
    JOBS[key] = {"title": title, "artist": artist, "status": "se descarca si se amprenteaza"}
    r = subprocess.run([sys.executable, os.path.join(fp.HERE, "fp.py"), "add", url, "--artist", artist, "--title", title],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        JOBS[key]["status"] = "esuat: " + (r.stderr.strip().splitlines() or ["eroare necunoscuta"])[-1][:160]
        time.sleep(30)
    JOBS.pop(key, None)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=os.path.join(fp.HERE, "static"), **k)

    def do_GET(self):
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
        # doar JSON: un site strain nu poate trimite application/json fara preflight, pe care nu il aprobam
        if self.path != "/api/songs" or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.send_error(400)
        try:
            d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)))
            url, artist, title = (str(d.get(k, "")).strip() for k in ("url", "artist", "title"))
        except (ValueError, AttributeError):
            return self.send_error(400)
        if not YT.match(url) or not (0 < len(artist) <= 120 and 0 < len(title) <= 120):
            return self.send_error(422, "Link YouTube, artist si titlu sunt obligatorii")
        threading.Thread(target=add_song, args=(url, artist, title), daemon=True).start()
        self.send_response(202)
        self.end_headers()

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="0 = toate posturile")
    ap.add_argument("--parallel", type=int, default=150, help="capturi simultane")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--port", type=int, default=8040)
    args = ap.parse_args()
    m = Monitor(parallel=args.parallel)
    sts = stations(args.refresh, args.limit)
    if not m.idx:
        print("Atentie: baza de amprente e goala, ruleaza intai fp.py add ...")
    for st in sts:
        threading.Thread(target=m.listen, args=(st,), daemon=True).start()
    print(f"{len(sts)} posturi monitorizate, 10 s la fiecare 30 s, maximum {args.parallel} capturi odata. Dashboard: http://localhost:{args.port}")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
