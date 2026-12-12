"""Test: telefonul trimite 12 s de WAV la /api/listen; serverul recunoaste piesa, o scrie ca '<loc> · Live'
cu punct pe harta, refuza cheia gresita si nu numara de doua ori aceeasi difuzare. Uz: python test_listen.py"""
import json, os, subprocess, tempfile, threading, time, urllib.request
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
    # liniste in sala: raspuns normal "nicio piesa", nu eroare
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anoisesrc=d=12:a=0.05", "-ar", "44100", clip], check=True)
    r = post("abc123")
    assert r["ok"] and r["song"] is None, r
    # fisa locatiei: piesa recunoscuta in sala, o singura difuzare (a doua mostra e aceeasi difuzare)
    now = time.time()
    page = urllib.request.urlopen(url + f"/api/fisa?loc=Romexpo&from={int(now - 3600)}&to={int(now + 60)}").read().decode()
    assert "Fișa locației: Romexpo" in page and "<td>Test</td><td>A</td>" in page and "<td class=n>1</td>" in page, page[:400]
    csv_ = urllib.request.urlopen(url + f"/api/fisa?loc=Romexpo&from={int(now - 3600)}&to={int(now + 60)}&format=csv").read().decode("utf-8-sig")
    assert "Test;A;;" in csv_, csv_
    assert "<script" not in monitor.location_sheet("<script>", now - 60, now)   # numele locului se scapa in HTML
    srv.shutdown()
    print("ok")
