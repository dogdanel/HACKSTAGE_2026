"""Test: detaliile clipurilor YouTube (vizualizari, like-uri) fara retea. Uz: python test_ytinfo.py
Cu YT_API_KEY vin din YouTube Data API (merge si pe server), altfel din yt-dlp; se reimprospateaza la 10 min, iar o
eroare (YouTube blocheaza serverul) se tine minte 5 min, ca pagina sa nu porneasca 20 de incercari la fiecare incarcare."""
import io, json, os
import monitor as m

assert m.iso_seconds("PT2M50S") == 170 and m.iso_seconds("PT1H2M") == 3720 and m.iso_seconds("P0D") == 0
assert m.iso_seconds("") is None and m.iso_seconds("2:50") is None

API = {"items": [{"snippet": {"title": "Irina Rimes x The Motans - Oare m-ai iubi (Official Video)", "channelTitle": "Irina Rimes",
                              "publishedAt": "2025-02-14T10:00:00Z"},
                  "statistics": {"viewCount": "1234567", "commentCount": "890"},   # like-urile ascunse lipsesc
                  "contentDetails": {"duration": "PT2M50S"}}]}
calls = []


def fake_urlopen(req, timeout=None):
    calls.append(req.full_url)
    return io.BytesIO(json.dumps(API).encode())


real = m.urllib.request.urlopen
m.urllib.request.urlopen = fake_urlopen
os.environ["YT_API_KEY"] = "cheie-test\r\n"   # cum ajunge din PowerShell prin stdin
url = "https://www.youtube.com/watch?v=CqnhdBrzbCY"
d = m.yt_info(url)
assert d == {"artist": "Irina Rimes x The Motans", "title": "Oare m-ai iubi", "channel": "Irina Rimes", "views": 1234567,
             "likes": None, "comments": 890, "uploaded": "20250214", "duration": 170, "id": "CqnhdBrzbCY",
             "full_title": "Irina Rimes x The Motans - Oare m-ai iubi (Official Video)", "heatmap": []}, d
assert "id=CqnhdBrzbCY" in calls[0] and "key=cheie-test" in calls[0]
assert m.video_stats("CqnhdBrzbCY") == d and len(calls) == 1   # din cache, fara a doua cerere
m.YT_CACHE[url] = (m.time.time() - m.YT_TTL - 1, d)            # dupa 10 min: cifre noi
API["items"][0]["statistics"]["viewCount"] = "1300000"
assert m.yt_info(url)["views"] == 1300000 and len(calls) == 2

# fara cheie: yt-dlp; o eroare (serverul blocat de YouTube) se tine minte, nu se reincearca la fiecare cerere
del os.environ["YT_API_KEY"]
tries = []
def blocked(u):
    tries.append(u)
    raise RuntimeError("Sign in to confirm you're not a bot")
m.yt_dlp_info = blocked
other = "https://www.youtube.com/watch?v=abcdefghijk"
for _ in range(3):
    try:
        m.yt_info(other)
        raise AssertionError("trebuia sa dea eroare")
    except RuntimeError as e:
        assert "not a bot" in str(e)
assert len(tries) == 1, tries
m.urllib.request.urlopen = real
print("ok")

# fara cheie API: login-ul Google al administratorului, salvat in volum, da tokenul pentru aceleasi cereri
import datetime, tempfile
import google_login
tmp = tempfile.mkdtemp()
m.YT_LOGIN = os.path.join(tmp, "youtube_login.json")
assert m.yt_login_token() is None   # fara login: yt-dlp, ca inainte
exp = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
json.dump({"token": "tok-test", "refresh_token": "ref", "client_id": "id", "client_secret": "s", "expiry": exp,
           "token_uri": "https://oauth2.googleapis.com/token", "scopes": google_login.SCOPES}, open(m.YT_LOGIN, "w"))
seen = []
def fake_urlopen2(req, timeout=None):
    seen.append((req.full_url, req.get_header("Authorization")))
    return io.BytesIO(json.dumps(API).encode())
m.urllib.request.urlopen = fake_urlopen2
m.YT_CACHE.clear()
d = m.yt_info("https://www.youtube.com/watch?v=CqnhdBrzbCY")
assert d["views"] == 1300000 and seen[0][1] == "Bearer tok-test" and "key=" not in seen[0][0], seen
m.urllib.request.urlopen = real

# clientul OAuth "Web application" din variabila GOOGLE_OAUTH_CLIENT (Railway): doar adresele inregistrate, pe https
os.environ["GOOGLE_OAUTH_CLIENT"] = json.dumps({"web": {"client_id": "id.apps.googleusercontent.com", "client_secret": "s",
    "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": "https://oauth2.googleapis.com/token",
    "redirect_uris": ["https://monitor.example.app/oauth2callback", "http://localhost:8040/oauth2callback"]}})
u = google_login.login_url("monitor.example.app", 8080, "https")
assert u.startswith("https://accounts.google.com/") and "redirect_uri=https%3A%2F%2Fmonitor.example.app%2Foauth2callback" in u, u
assert "youtube.readonly" in u and "prompt=consent" in u and "access_type=offline" in u
for host, scheme in (("monitor.example.app", "http"), ("altceva.app", "https")):
    try:
        google_login.login_url(host, 8080, scheme); raise AssertionError("trebuia refuzat")
    except ValueError as e:
        assert "nu e înregistrată" in str(e)
assert google_login.login_url("localhost:8040", 8040).startswith("https://accounts.google.com/")
assert google_login.finish_login({"state": "necunoscut"}, 8080, True) == ("/", None)   # state falsificat: fara cookie
del os.environ["GOOGLE_OAUTH_CLIENT"]
print("ok login")

# cardul "Ultimul videoclip": cine e logat cu Google foloseste tokenul lui (clipul poate fi privat), nu yt-dlp
from http.server import ThreadingHTTPServer
import threading, urllib.error
class FakeCreds:
    valid, token = True, "tok-sesiune"
google_login.SESSIONS["sid-test"] = FakeCreds()
seen.clear()
m.urllib.request.urlopen = fake_urlopen2
srv = ThreadingHTTPServer(("127.0.0.1", 0), m.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
m.PORT = srv.server_port
req = real(m.urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/api/video?id=Had4Qkh8E3U",
           headers={"Cookie": f"{google_login.cookie_name(m.PORT)}=sid-test"}), timeout=10)
assert json.load(req)["views"] == 1300000 and seen[-1][1] == "Bearer tok-sesiune", seen
srv.shutdown()
m.urllib.request.urlopen = real
print("ok video privat")

# administratorul = cine e conectat cu Google (fara parola); vizitatorul nelogat de pe server nu e
class FakeReq:
    def __init__(self, cookie=""):
        self.client_address, self.headers = ("10.0.0.5", 1234), {"Cookie": cookie}
os.environ["AMPRENTA_ADMIN"] = "parola-test"
assert m.Handler.admin(FakeReq(f"{google_login.cookie_name(m.PORT)}=sid-test"))
assert not m.Handler.admin(FakeReq())
assert not m.Handler.admin(FakeReq(f"{google_login.cookie_name(m.PORT)}=sid-falsificat"))
del os.environ["AMPRENTA_ADMIN"]
print("ok admin google")

# Fan Pulse pe server: comentariile vin din YouTube Data API (commentThreads), nu din yt-dlp (blocat pe Railway)
def thread(cid, author, text, likes, owner=False, replies=()):
    sn = lambda a, t, l, o: {"authorDisplayName": a, "textOriginal": t, "likeCount": l, "publishedAt": "2026-12-01T10:00:00Z",
                             "authorChannelId": {"value": "UCartist" if o else "UC" + a}}
    return {"id": cid, "snippet": {"channelId": "UCartist", "topLevelComment": {"id": cid, "snippet": sn(author, text, likes, owner)}},
            "replies": {"comments": [{"id": cid + "." + r[0], "snippet": sn(*r, True)} for r in replies]}}
PAGES = [{"items": [thread("c1", "Ana", "Superba piesa! 1:20 e cel mai tare moment", 50),
                    thread("c2", "Ion", "Vino la Cluj cu un concert!", 12, replies=[("Irina", "Venim curand!", 30)])],
          "nextPageToken": "p2"},
         {"items": [thread("c3", "Dan", "Nu imi place deloc, slaba", 1)]}]
seen = []
def fake_api(req, timeout=None):
    seen.append(req.full_url)
    if "/videos?" in req.full_url:
        return io.BytesIO(json.dumps(API).encode())
    return io.BytesIO(json.dumps(PAGES[1 if "pageToken=p2" in req.full_url else 0]).encode())
m.urllib.request.urlopen = fake_api
m.fanpulse.fetch = lambda *a: (_ for _ in ()).throw(AssertionError("yt-dlp nu trebuia folosit"))
os.environ["YT_API_KEY"] = "cheie-test"
m.fan_job.update(running=True, url="u", msg="", pct=2, total=None, yt_total=None, result=None, error=None)
m.run_fan("https://www.youtube.com/watch?v=CqnhdBrzbCY")
r = m.fan_job["result"]
assert m.fan_job["error"] is None and not m.fan_job["running"], m.fan_job["error"]
assert r["analyzed"] == 4 and r["total"] == 890, (r["analyzed"], r["total"])
assert sum("commentThreads" in u for u in seen) == 2 and all("key=cheie-test" in u for u in seen)
assert any(c["artist"] and c["reply"] for c in r["comments"])   # raspunsul artistului e recunoscut
m.urllib.request.urlopen = real
del os.environ["YT_API_KEY"]
print("ok fan pulse prin api")

# tabloul de bord fara login in pagina: ultimele clipuri vin din canalul conectat pe server
srv = ThreadingHTTPServer(("127.0.0.1", 0), m.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
m.PORT = srv.server_port
CH = {"channel": "Canalul serverului", "avatar": None, "videos": [{"id": "Had4Qkh8E3U", "title": "Cel mai nou", "published": "2026-12-12"}]}
m.server_videos = lambda: CH
me = json.load(real(f"http://127.0.0.1:{srv.server_port}/api/me", timeout=10))
assert me["videos"][0]["id"] == "Had4Qkh8E3U" and me["from_server"] and not me["logged_in"], me
m.server_videos = lambda: (_ for _ in ()).throw(RuntimeError("login expirat"))
try:
    real(f"http://127.0.0.1:{srv.server_port}/api/me", timeout=10)
    raise AssertionError("fara canal trebuia 401")
except m.urllib.error.HTTPError as e:
    assert e.code == 401 and json.load(e) == {"logged_in": False}
srv.shutdown()
print("ok canal server")

# piesa adaugata din fisier: serverul ii cauta clipul YouTube, ca pagina sa arate poza clipului
import tempfile as _t, fp as _fp
_fp.DB = os.path.join(_t.mkdtemp(), "t.db")
c = _fp.db()
c.execute("INSERT INTO songs(artist,title,source,seconds,n_hashes) VALUES('Tzanca Uraganu','Bun venit','fisier: t.mp3',147,1)")
c.execute("INSERT INTO songs(artist,title,source,seconds,n_hashes) VALUES('A','B','https://www.youtube.com/watch?v=CqnhdBrzbCY',1,1)")
c.commit()
asked = []
m.find_youtube = lambda a, t: asked.append((a, t)) or "PPBIP53pnm4"
m.link_youtube(); m.link_youtube()   # a doua oara nu mai cauta
assert asked == [("Tzanca Uraganu", "Bun venit")], asked
yts = {s["artist"]: s["yt"] for s in m.state()["songs"]}
assert yts == {"Tzanca Uraganu": "PPBIP53pnm4", "A": "CqnhdBrzbCY"}, yts
print("ok clip pentru piesa din fisier")
