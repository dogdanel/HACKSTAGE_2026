"""Releul YouTube: YouTube blocheaza serverele (Railway), dar nu si laptopul. Scriptul intreaba serverul ce clip
are de adus, il descarca aici cu studio/download.py si il urca pe server, unde Studio porneste singur.
La fel aduce si comentariile cerute de pagina Fani (Fan Pulse).
Uz: AMPRENTA_TOKEN=<cheia telefoanelor> python releu.py https://<server>      (ramane pornit; Ctrl+C il opreste)"""
import json, os, sys, tempfile, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "studio"))
sys.path.insert(0, os.path.join(HERE, ".."))   # fanpulse.py: comentariile pentru pagina Fani


def call(base, token, query="", body=None, size=0):
    h = {"X-Token": token}
    if body is not None:
        h.update({"Content-Type": "application/octet-stream", "Content-Length": str(size)})
    req = urllib.request.Request(base + "/api/relay" + query, data=body, headers=h, method="POST" if body is not None else "GET")
    return json.load(urllib.request.urlopen(req, timeout=900))


def fetch(base, token, url, audio_only=False):
    from download import download   # importat aici: cere yt-dlp si ffmpeg doar cand chiar descarca
    with tempfile.TemporaryDirectory() as d:
        audio, video = download(url, d)
        files = (audio,) if audio_only else (video, audio)   # pentru amprenta ajunge MP3-ul
        for i, p in enumerate(files):   # audio la urma: ?done=1 porneste Studio cand are tot
            q = "?name=" + urllib.parse.quote(p.name) + ("&done=1" if i == len(files) - 1 else "")
            print(f"urc {p.name} ({p.stat().st_size / 2**20:.1f} MiB)", flush=True)
            with open(p, "rb") as f:   # fisierul e trimis pe bucati, nu incarcat tot in memorie
                call(base, token, q, f, p.stat().st_size)


def comments(base, token, url):
    """Fan Pulse: comentariile clipului, luate de aici cu yt-dlp, trimise serverului in forma yt-dlp."""
    import fanpulse
    try:
        info = fanpulse.fetch(url)
        keep = ("id", "author", "text", "like_count", "timestamp", "parent", "author_is_uploader")
        body = json.dumps({"title": info.get("title"), "duration": info.get("duration"), "comment_count": info.get("comment_count"),
                           "comments": [{k: c.get(k) for k in keep} for c in info.get("comments") or []]}).encode()
        print(f"urc {len(info.get('comments') or [])} comentarii", flush=True)
        req = urllib.request.Request(base + "/api/relay/comments", data=body, method="POST",
                                     headers={"X-Token": token, "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=300).read()
    except Exception as e:   # serverul afla motivul, ca sa nu astepte degeaba
        print("!", e, flush=True)
        req = urllib.request.Request(base + "/api/relay/comments?fail=" + urllib.parse.quote(str(e).splitlines()[-1][:200]),
                                     data=b"x", method="POST", headers={"X-Token": token})
        urllib.request.urlopen(req, timeout=30).read()


def main():
    if len(sys.argv) != 2 or not os.environ.get("AMPRENTA_TOKEN"):
        sys.exit(__doc__)
    base, token = sys.argv[1].rstrip("/"), os.environ["AMPRENTA_TOKEN"]
    print("releu pornit pentru", base, flush=True)
    while True:
        try:
            ask = call(base, token)
            if ask.get("comments"):
                print("serverul cere comentariile pentru", ask["comments"], flush=True)
                comments(base, token, ask["comments"])
            url = ask["url"]
            if url:
                print("serverul cere", url, flush=True)
                try:
                    fetch(base, token, url, ask.get("audio"))
                    print("gata, serverul face amprenta" if ask.get("audio") else "gata, Studio porneste pe server", flush=True)
                except Exception as e:   # descarcarea sau urcarea a picat: serverul afla, ca sa nu astepte degeaba
                    print("!", e, flush=True)
                    call(base, token, "?fail=" + urllib.parse.quote(str(e).splitlines()[-1][:200]), b"x", 1)
        except (urllib.error.URLError, OSError, ValueError) as e:
            print("serverul nu raspunde:", e, flush=True)
        time.sleep(3)


if __name__ == "__main__":
    main()
