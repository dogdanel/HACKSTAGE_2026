"""Test: telefonul trimite 12 s de WAV la /api/listen; serverul recunoaste piesa, o scrie ca '<loc> · Live'
cu punct pe harta, refuza cheia gresita si nu numara de doua ori aceeasi difuzare. Uz: python test_listen.py"""
import json, os, subprocess, tempfile, threading, time, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
import fp, monitor
from test_fp import song

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    fp.DB, fp.FPDIR = os.path.join(d, "t.db"), d
    a, clip = os.path.join(d, "a.wav"), os.path.join(d, "clip.wav")
    song(a, 1); fp.add(a, "Test", "A")
    # ca la microfonul telefonului: 44,1 kHz, filtrat, cu zgomot de sala
    subprocess.run(["ffmpeg", "-v", "error", "-ss", "30", "-t", "12", "-i", a, "-af", "highpass=f=150,lowpass=f=5000",
                    "-ar", "44100", clip], check=True)
    monitor.TOKEN, monitor.MON = "abc123", monitor.Monitor()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), monitor.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"

    def post(token):
        req = urllib.request.Request(url + "/api/listen?loc=Romexpo", data=open(clip, "rb").read(),
                                     headers={"Content-Type": "audio/wav", "X-Token": token})
        try:
            return json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError as e:
            return e.code

    assert post("gresit") == 403
    r = post("abc123")
    print(r)
    assert r["ok"] and r["song"] == {"artist": "Test", "title": "A"} and abs(r["offset_s"] - 30) < 1
    post("abc123")   # aceeasi difuzare, a doua mostra
    rows = fp.db().execute("SELECT station, COUNT(*) FROM detections GROUP BY station").fetchall()
    assert rows == [("Romexpo · Live", 1)], rows
    assert monitor.station_loc("Romexpo · Live") == (44.4767, 26.0712)
    # cifra din coltul piesei = difuzarile din ultimele 24 h, aceeasi ca "24 h" din fereastra piesei
    song = monitor.state()["songs"][0]
    assert song["plays_24h"] == 1 == monitor.song_stats(song["id"], time.time() - 86400, time.time() + 1)["total"], song
    # liniste in sala: raspuns normal "nicio piesa", nu eroare
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anoisesrc=d=12:a=0.05", "-ar", "44100", clip], check=True)
    r = post("abc123")
    assert r["ok"] and r["song"] is None, r
    # fisa locatiei: piesa recunoscuta in sala, o singura difuzare (a doua mostra e aceeasi difuzare)
    now = time.time()
    # releul YouTube: cu cheia buna afla clipul cerut si urca fisierele in studio/input/
    def relay(q="", body=None, token="abc123"):
        req = urllib.request.Request(url + "/api/relay" + q, data=body, headers={"X-Token": token}, method="POST" if body is not None else "GET")
        try:
            r = urllib.request.urlopen(req, timeout=30)
            return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, None
    old_studio, monitor.STUDIO = monitor.STUDIO, tempfile.mkdtemp()
    os.makedirs(os.path.join(monitor.STUDIO, "input"))
    assert relay(token="gresit")[0] == 403
    # Fan Pulse prin releu: serverul cere comentariile, laptopul le trimite ca JSON
    def cpost(q, body):
        req = urllib.request.Request(url + "/api/relay/comments" + q, data=body, headers={"X-Token": "abc123"}, method="POST")
        try:
            return urllib.request.urlopen(req, timeout=30).status
        except urllib.error.HTTPError as e:
            return e.code
    assert cpost("", b"{}") == 409                         # nimic cerut
    got = []
    t = threading.Thread(target=lambda: got.append(monitor.relay_comments("https://youtu.be/abcdefghijk", wait=20)))
    t.start(); time.sleep(1.5)
    assert relay() == (200, {"url": None, "audio": False, "comments": "https://youtu.be/abcdefghijk"})
    assert cpost("", b"nu e json") == 400
    assert cpost("", json.dumps({"title": "T", "comments": [{"text": "super", "like_count": 3}]}).encode()) == 200
    t.join(10)
    assert got and got[0]["comments"][0]["text"] == "super" and monitor.RELAY_FAN["url"] is None
    assert relay() == (200, {"url": None, "audio": False, "comments": None})
    assert relay("?name=a.mp4", b"x")[0] == 409            # nimic cerut: nu primeste fisiere
    logs = []
    t = threading.Thread(target=lambda: logs.append(monitor.relay_fetch("https://youtu.be/abcdefghijk", logs.append, wait=20)))
    t.start(); time.sleep(1.5)
    assert relay() == (200, {"url": "https://youtu.be/abcdefghijk", "audio": False, "comments": None})
    assert relay("?name=a.exe", b"x")[0] == 400            # doar audio/video
    assert relay("?name=..%2F..%2Fclip.mp4", b"video")[0] == 200   # numele ramane in input/
    assert relay("?name=clip.mp3&done=1", b"audio")[0] == 200
    t.join(10)
    assert logs[-1] is True and sorted(f for f in os.listdir(os.path.join(monitor.STUDIO, "input")) if f != "vechi") == ["clip.mp3", "clip.mp4"]
    assert open(os.path.join(monitor.STUDIO, "input", "clip.mp4"), "rb").read() == b"video"
    t = threading.Thread(target=lambda: logs.append(monitor.relay_fetch("https://youtu.be/abcdefghijk", logs.append, wait=20)))
    t.start(); time.sleep(1.5)
    assert relay("?fail=blocat", b"x")[0] == 200
    t.join(10)
    assert logs[-1] is False and "blocat" in logs[-2]
    assert os.listdir(os.path.join(monitor.STUDIO, "input")) == ["vechi"]   # piesa veche a fost mutata, nu stearsa
    monitor.STUDIO = old_studio

    page = urllib.request.urlopen(url + f"/api/fisa?loc=Romexpo&from={int(now - 3600)}&to={int(now + 60)}").read().decode()
    assert "Fișa locației: Romexpo" in page and "<td>Test</td><td>A</td>" in page and "<td class=n>1</td>" in page, page[:400]
    csv_ = urllib.request.urlopen(url + f"/api/fisa?loc=Romexpo&from={int(now - 3600)}&to={int(now + 60)}&format=csv").read().decode("utf-8-sig")
    assert "Test;A;;" in csv_, csv_
    assert "<script" not in monitor.location_sheet("<script>", now - 60, now)   # numele locului se scapa in HTML
    # piesa urcata de pe calculator la "Adauga piesa": serverul o scrie temporar, o da la amprentat cu numele ei, apoi o sterge
    import base64
    seen = []
    real_add, monitor.add_song = monitor.add_song, lambda path, a, t, src=None: seen.append((os.path.exists(path), a, t, src, path))
    def add(body):
        req = urllib.request.Request(url + "/api/songs", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        try:
            return urllib.request.urlopen(req).status
        except urllib.error.HTTPError as e:
            return e.code
    wav = "data:audio/wav;base64," + base64.b64encode(open(clip, "rb").read()).decode()
    assert add({"artist": "Test", "title": "B", "audio": wav, "audio_name": "Test - B.wav"}) == 202
    for _ in range(50):
        if seen: break
        time.sleep(0.1)
    ok, a_, t_, src, path = seen[0]
    assert ok and (a_, t_, src) == ("Test", "B", "fisier: Test - B.wav"), seen
    time.sleep(0.2)
    assert not os.path.exists(path)   # audio-ul nu ramane pe disc
    assert add({"artist": "Test", "title": "B", "audio": wav, "audio_name": "x.exe"}) == 422
    assert add({"artist": "Test", "title": "B"}) == 422   # nici link, nici fisier
    YTU = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    monitor.RELAY["seen"] = 0
    assert add({"url": YTU, "artist": "Test", "title": "B"}) == 422   # fara releu linkul YouTube nu e primit
    assert len(seen) == 1
    # cu releul pornit: releul aduce doar MP3-ul intr-un dosar temporar, apoi piesa se amprenteaza cu linkul ca sursa
    monitor.RELAY["seen"] = time.time()
    assert add({"url": "https://evil.example/x", "artist": "Test", "title": "B"}) == 422
    assert add({"url": YTU, "artist": "Test", "title": "C"}) == 202
    for _ in range(50):
        if monitor.RELAY["url"]: break
        time.sleep(0.1)
    assert relay() == (200, {"url": YTU, "audio": True, "comments": None})
    assert relay("?name=Test%20-%20C.mp3&done=1", b"audio-mp3")[0] == 200
    for _ in range(50):
        if len(seen) == 2: break
        time.sleep(0.1)
    ok, a_, t_, src, path = seen[1]
    assert ok and (a_, t_, src) == ("Test", "C", YTU) and path.endswith("Test - C.mp3"), seen
    monitor.RELAY["seen"] = 0
    monitor.add_song = real_add
    # pe server (AMPRENTA_ADMIN setata): panoul cere parola, telefonul si actualizarea aplicatiei nu
    os.environ["AMPRENTA_ADMIN"] = "parola-test"
    def code(path, pw=None):
        h = {"Authorization": "Basic " + base64.b64encode(f"admin:{pw}".encode()).decode()} if pw else {}
        try:
            return urllib.request.urlopen(urllib.request.Request(url + path, headers=h)).status
        except urllib.error.HTTPError as e:
            return e.code
    assert code("/api/state") == 401 and code("/api/state", "gresit") == 401 and code("/api/state", "parola-test") == 200
    assert code(f"/api/fisa?loc=Romexpo&from={int(now - 60)}&to={int(now)}") == 401
    assert post("abc123")["ok"] and code("/health") == 200
    os.environ["AMPRENTA_OPEN"] = "1"   # demo deschis: panoul merge fara parola, chiar daca parola ramane setata
    assert code("/api/state") == 200
    # demo deschis, dar stergerile si emailurile fanilor raman sub parola
    old_rel, monitor.RELEASES = monitor.RELEASES, os.path.join(d, "lansari.json")
    monitor.save_releases([{**monitor.planner.new_release("Piesa", "2099-03-05"), "id": 1, "slug": "x/piesa",
                            "fans": [{"email": "fan@x.ro", "consent_at": "2099-01-01"}]}])
    def send(path, body, pw=None):
        h = {"Content-Type": "application/json"}
        if pw:
            h["Authorization"] = "Basic " + base64.b64encode(f"admin:{pw}".encode()).decode()
        req = urllib.request.Request(url + path, data=json.dumps(body).encode(), headers=h)
        try:
            r = urllib.request.urlopen(req)
            return r.status, json.load(r) if r.headers.get("Content-Type") == "application/json" else None
        except urllib.error.HTTPError as e:
            return e.code, json.load(e) if e.headers.get("Content-Type") == "application/json" else None
    def releases(pw=None):
        h = {"Authorization": "Basic " + base64.b64encode(f"admin:{pw}".encode()).decode()} if pw else {}
        return json.load(urllib.request.urlopen(urllib.request.Request(url + "/api/releases", headers=h)))
    r = releases()
    assert "fans" not in r[0] and r[0]["stats"]["fans"] == 1   # numarul fanilor, fara adrese
    assert releases("parola-test")[0]["fans"][0]["email"] == "fan@x.ro"
    assert send("/api/releases", {"action": "delete", "id": 1}) == (403, {"error": "Ștergerea cere conectarea cu Google.", "login": "/login"})
    assert send("/api/songs/delete", {"id": 1})[0] == 403
    st, rs = send("/api/releases", {"action": "task", "id": 1, "task": "pitch", "done": True})   # restul Lansarii merge
    assert st == 200 and "fans" not in rs[0] and "pitch" in rs[0]["done"]
    # /admin trimite la login-ul Google (fara client Google in test: inapoi in panou cu mesajul de eroare)
    assert code("/admin") == 200 and code("/admin", "parola-test") == 200
    assert send("/api/releases", {"action": "delete", "id": 1}, "parola-test") == (200, [])
    monitor.RELEASES = old_rel
    del os.environ["AMPRENTA_OPEN"]
    assert code("/api/state") == 401   # comutatorul scos: parola e ceruta din nou
    assert send("/api/songs/delete", {"id": 99}, "parola-test")[0] == 404   # cu parola, stergerea ajunge la piesa
    # Studio din panou: variantele audio (sped up, slowed + reverb) se fac implicit; bifa scoasa le opreste
    cmds = []
    class FakeProc:
        def __init__(self, cmd, **k): cmds.append(cmd); self.stdout = iter(())
        def wait(self): return 0
    real_popen, monitor.subprocess.Popen = monitor.subprocess.Popen, FakeProc
    old_studio, monitor.STUDIO = monitor.STUDIO, tempfile.mkdtemp()
    os.makedirs(os.path.join(monitor.STUDIO, "input"))
    monitor.run_studio("", "", upload=None)
    monitor.run_studio("", "", upload=None, variante=False)
    monitor.subprocess.Popen, monitor.STUDIO = real_popen, old_studio
    assert "--fara-variante" not in cmds[0] and "--fara-variante" in cmds[1], cmds
    del os.environ["AMPRENTA_ADMIN"]
    srv.shutdown()
    print("ok")
