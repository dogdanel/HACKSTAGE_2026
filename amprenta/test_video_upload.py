"""Test: videoclipul piesei urcat din pagina, in formatele folosite azi. Uz: python test_video_upload.py
Clipul vine ca fisier brut la /api/studio/video, apoi Studio il primeste mereu ca MP4 H.264 (cel H.264 din MP4 ramane
neatins), iar daca nu s-a urcat si piesa, sunetul se ia din clip. Fara retea; foloseste ffmpeg-ul din PATH."""
import json, os, shutil, subprocess, tempfile, threading, time, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
import monitor

os.environ.pop("AMPRENTA_ADMIN", None)   # de pe 127.0.0.1 fara parola: administratorul (laptopul)
FORMATS = {   # extensie -> codec video, codec audio (cum le scot camerele, editoarele si DVD-urile)
    "mkv": ("libx264", "aac"), "avi": ("mjpeg", "libmp3lame"), "mpg": ("mpeg2video", "mp2"),
    "wmv": ("wmv2", "wmav2"), "flv": ("flv", "libmp3lame"), "mov": ("mpeg4", "aac"), "mp4": ("libx264", "aac"),
}

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    old_studio, monitor.STUDIO = monitor.STUDIO, os.path.join(d, "studio")
    inp = os.path.join(monitor.STUDIO, "input")
    os.makedirs(inp)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), monitor.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"

    def make(name, vcodec, acodec, audio=True):
        path = os.path.join(d, name)
        src = ["-f", "lavfi", "-i", "testsrc=d=3:s=320x240:r=25"] + (["-f", "lavfi", "-i", "sine=f=440:d=3"] if audio else [])
        subprocess.run(["ffmpeg", "-v", "error", "-y", *src, "-c:v", vcodec, *(["-c:a", acodec] if audio else []),
                        "-pix_fmt", "yuvj420p" if vcodec == "mjpeg" else "yuv420p", "-shortest", path], check=True)
        return path

    def upload(path, name=None, ctype="application/octet-stream"):
        req = urllib.request.Request(url + "/api/studio/video?name=" + urllib.parse.quote(name or os.path.basename(path)),
                                     data=open(path, "rb").read(), headers={"Content-Type": ctype}, method="POST")
        try:
            r = urllib.request.urlopen(req, timeout=30)
            return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read()
            return e.code, json.loads(body) if body.startswith(b"{") else None

    def studio(uid, audio=None):
        """Ce face start_studio + studio_extras, fara sa porneasca run.py."""
        v = monitor.UPLOADS.pop(uid)
        up = {"cover": None, "video": v["path"], "video_name": v["name"], "name": "Artist - Titlu"}
        if audio:
            up.update(audio=open(audio, "rb").read(), ext=".wav")
        monitor.studio_job["log"] = []
        monitor.studio_extras("", up)
        return sorted(f for f in os.listdir(inp) if os.path.isfile(os.path.join(inp, f)))

    for ext, (vc, ac) in FORMATS.items():
        st, r = upload(make(f"clip.{ext}", vc, ac))
        assert st == 200 and len(r["id"]) == 16, (ext, st, r)
        files = studio(r["id"])
        kept = ext == "mp4"   # H.264 in MP4: fara recodare
        assert files == ["Artist - Titlu.mp3", "Artist - Titlu.mp4"], (ext, files)
        dur, codec, has_audio = monitor.probe_video(os.path.join(inp, "Artist - Titlu.mp4"))
        assert codec == "h264" and has_audio and 2.5 < dur < 3.5, (ext, dur, codec, has_audio)
        log = " | ".join(monitor.studio_job["log"])
        how = "pastrat" if "il folosesc cum e" in log else "mutat in MP4" if "fara sa recodez" in log else "convertit" if "clip convertit" in log else "?"
        assert how == ("pastrat" if kept else "mutat in MP4" if vc == "libx264" else "convertit"), (ext, log)
        assert os.listdir(monitor.upload_dir()) == [], ext   # fisierul urcat nu ramane in urma
        print(f"{ext}: {vc} -> {codec}, {how}, sunet extras")

    # clip + piesa urcata: sunetul ramane cel urcat, nu se extrage din clip
    wav = os.path.join(d, "piesa.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=330:d=3", wav], check=True)
    assert studio(upload(make("c.mkv", "mpeg4", "aac"))[1]["id"], audio=wav) == ["Artist - Titlu.mp4", "Artist - Titlu.wav"]
    # clip fara sunet si fara piesa: refuz clar, Studio nu porneste
    try:
        studio(upload(make("mut.mkv", "mpeg4", None, audio=False))[1]["id"])
        raise AssertionError("trebuia refuzat")
    except RuntimeError as e:
        assert "nu are sunet" in str(e)
    # refuzuri la incarcare
    assert upload(wav, name="piesa.exe")[0] == 415
    assert upload(wav, name="x.mkv", ctype="text/plain")[0] == 400   # formularele altor site-uri nu pot trimite octet-stream
    junk = os.path.join(d, "stricat.avi"); open(junk, "wb").write(b"nu e video" * 100)
    try:
        studio(upload(junk)[1]["id"])
        raise AssertionError("trebuia refuzat")
    except RuntimeError as e:
        assert "nu contine video" in str(e), e
    # /api/studio cu un id necunoscut (expirat): 422, nu porneste nimic
    req = urllib.request.Request(url + "/api/studio", data=json.dumps({"video": "0" * 16, "greutati": [1, 0, 0]}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=10); raise AssertionError("trebuia 422")
    except urllib.error.HTTPError as e:
        assert e.code == 422 and not monitor.studio_job["running"]
    # zonele fierbinti din audio: piesa de pe calculator -> curba de 100 de bucati si hook-ul
    song = os.path.join(d, "Artist - Piesa.mp3")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=220:duration=40:sample_rate=22050",
                    "-af", "volume='if(between(t,20,30),1,0.2)':eval=frame", song], check=True)
    def heat(name, body, ctype="application/octet-stream"):
        req = urllib.request.Request(url + "/api/heat?name=" + urllib.parse.quote(name), data=body,
                                     headers={"Content-Type": ctype}, method="POST")
        try:
            r = urllib.request.urlopen(req, timeout=300); return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")[:300]
    st, h = heat("Artist - Piesa.mp3", open(song, "rb").read())
    assert st == 200 and len(h["heatmap"]) == 100 and 39 < h["duration"] < 41, (st, h)
    peak = max(h["heatmap"], key=lambda x: x[2])
    assert 19 <= peak[0] <= 31 and h["hook"][1] - h["hook"][0] <= 10, (peak, h["hook"])   # partea tare a piesei
    assert heat("text.txt", b"abc")[0] == 415 and heat("a.mp3", b"abc", "application/json")[0] == 400
    assert heat("gol.mp3", b"nu e audio")[0] == 422
    print("zone fierbinti din fisier: varf la", peak[0], "s, hook", h["hook"])
    # fara releu: un link YouTube singur nu porneste Studio (YouTube blocheaza serverul)
    req = urllib.request.Request(url + "/api/studio", data=json.dumps({"url": "https://www.youtube.com/watch?v=CqnhdBrzbCY",
                                 "greutati": [1, 0, 0]}).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=10); raise AssertionError("trebuia 422")
    except urllib.error.HTTPError as e:
        assert e.code == 422 and not monitor.studio_job["running"]
    # cu releul pornit (un laptop a intrebat de curand), linkul YouTube porneste iar Studio
    st = lambda: json.load(urllib.request.urlopen(url + "/api/relay/status", timeout=10))
    assert st() == {"online": False}
    monitor.RELAY["seen"] = time.time()
    assert st() == {"online": True}
    ran, real_run = [], monitor.run_studio
    monitor.run_studio = lambda *a: ran.append(a) or monitor.studio_job.update(running=False)
    assert urllib.request.urlopen(req, timeout=10).status == 202
    for _ in range(50):
        if ran: break
        time.sleep(0.1)
    assert ran[0][0] == "https://www.youtube.com/watch?v=CqnhdBrzbCY", ran
    monitor.run_studio, monitor.RELAY["seen"] = real_run, 0.0
    # dupa o repornire, panoul arata ultimul rezultat de pe disc (exemplul), nu un Studio gol
    old_out, monitor.STUDIO_OUT = monitor.STUDIO_OUT, os.path.join(d, "out")
    for name, t in (("Vechi", 100), ("Nou", 200), ("Fara clipuri", 300)):
        os.makedirs(os.path.join(monitor.STUDIO_OUT, name))
        if name != "Fara clipuri":
            open(os.path.join(monitor.STUDIO_OUT, name, "ugc.mp4"), "wb").close()
        os.utime(os.path.join(monitor.STUDIO_OUT, name), (t, t))
    monitor.studio_job.update(running=False, ok=None, dir=None, url=None, log=[])
    st = monitor.studio_state()
    assert st["dir"] == "Nou" and st["ok"] and [f["name"] for f in st["files"]] == ["ugc.mp4"], st
    monitor.STUDIO_OUT = old_out
    srv.shutdown()
    monitor.STUDIO = old_studio
print("ok")
