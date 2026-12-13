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


def fake_urlopen(url, timeout=None):
    calls.append(url)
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
