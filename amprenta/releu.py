"""Releul YouTube: YouTube blocheaza serverele (Railway), dar nu si laptopul. Scriptul intreaba serverul ce clip
are de adus, il descarca aici cu studio/download.py si il urca pe server, unde Studio porneste singur.
Uz: AMPRENTA_TOKEN=<cheia telefoanelor> python releu.py https://<server>      (ramane pornit; Ctrl+C il opreste)"""
import json, os, sys, tempfile, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "studio"))


def call(base, token, query="", body=None, size=0):
    h = {"X-Token": token}
    if body is not None:
        h.update({"Content-Type": "application/octet-stream", "Content-Length": str(size)})
    req = urllib.request.Request(base + "/api/relay" + query, data=body, headers=h, method="POST" if body is not None else "GET")
    return json.load(urllib.request.urlopen(req, timeout=900))


def fetch(base, token, url):
    from download import download   # importat aici: cere yt-dlp si ffmpeg doar cand chiar descarca
    with tempfile.TemporaryDirectory() as d:
        audio, video = download(url, d)
        for i, p in enumerate((video, audio)):   # audio la urma: ?done=1 porneste Studio cand are tot
            q = "?name=" + urllib.parse.quote(p.name) + ("&done=1" if i else "")
            print(f"urc {p.name} ({p.stat().st_size / 2**20:.1f} MiB)", flush=True)
            with open(p, "rb") as f:   # fisierul e trimis pe bucati, nu incarcat tot in memorie
                call(base, token, q, f, p.stat().st_size)


def main():
    if len(sys.argv) != 2 or not os.environ.get("AMPRENTA_TOKEN"):
        sys.exit(__doc__)
    base, token = sys.argv[1].rstrip("/"), os.environ["AMPRENTA_TOKEN"]
    print("releu pornit pentru", base, flush=True)
    while True:
        try:
            url = call(base, token)["url"]
            if url:
                print("serverul cere", url, flush=True)
                try:
                    fetch(base, token, url)
                    print("gata, Studio porneste pe server", flush=True)
                except Exception as e:   # descarcarea sau urcarea a picat: serverul afla, ca sa nu astepte degeaba
                    print("!", e, flush=True)
                    call(base, token, "?fail=" + urllib.parse.quote(str(e).splitlines()[-1][:200]), b"x", 1)
        except (urllib.error.URLError, OSError, ValueError) as e:
            print("serverul nu raspunde:", e, flush=True)
        time.sleep(3)


if __name__ == "__main__":
    main()
