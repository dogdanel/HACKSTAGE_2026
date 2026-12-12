"""Monitorizare radio: fiecare post e ascultat 10 s la fiecare 30 s, mostra se amprenteaza si se cauta in baza.
Porneste si dashboard-ul pe http://localhost:8040.

Uz:
  python monitor.py                  # primele 60 de posturi RO dupa popularitate
  python monitor.py --limit 0        # toate posturile din lista (vezi README: costa banda si CPU)
  python monitor.py --refresh        # reia lista de posturi de pe radio-browser.info
"""
import argparse, json, os, random, threading, time, urllib.request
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
    def __init__(self, window=10, every=30):
        self.window, self.every = window, every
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
                y = fp.decode(st["url"], self.window, timeout=self.window + 15)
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
           for r in c.execute("SELECT * FROM detections ORDER BY ts DESC LIMIT 60")]
    sts = [dict(zip(("name", "url", "ts", "ok", "note"), r))
           for r in c.execute("SELECT * FROM station_status ORDER BY station")]
    return {"now": time.time(), "songs": songs, "detections": det, "stations": sts}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=os.path.join(fp.HERE, "static"), **k)

    def do_GET(self):
        if self.path.startswith("/api/state"):
            body = json.dumps(state()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            super().do_GET()

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--port", type=int, default=8040)
    args = ap.parse_args()
    m = Monitor()
    sts = stations(args.refresh, args.limit)
    if not m.idx:
        print("Atentie: baza de amprente e goala, ruleaza intai fp.py add ...")
    for st in sts:
        threading.Thread(target=m.listen, args=(st,), daemon=True).start()
    print(f"{len(sts)} posturi monitorizate, 10 s la fiecare 30 s. Dashboard: http://localhost:{args.port}")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
