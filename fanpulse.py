"""Fan Pulse: what fans say about a YouTube video, and which moments they liked or didn't.

Usage: python fanpulse.py <youtube url>
       python fanpulse.py --test
Needs: pip install yt-dlp   (comments are read the same way the YouTube page shows them; no API key)
"""
import re
import sys
from collections import Counter
import time
import unicodedata

MAX_COMMENTS = "all"  # toate comentariile, cu raspunsuri (~1-2 min la 1.500); pune un numar ca sa iei doar primele N

# shortcut: word lists miss sarcasm and slang; swap for an LLM classifier (Claude Haiku) once you have an API key
POS_WORDS = {
    "superb", "super", "frumos", "frumoasa", "minunat", "minunata", "genial", "geniala", "fain", "faina", "tare",
    "bomba", "top", "smecher", "smechera", "perfect", "perfecta", "iubesc", "ador", "bravo", "felicitari",
    "excelent", "emotionant", "frisoane", "wow", "hit", "senzational", "magic", "magica", "legenda",
    "love", "amazing", "best", "fire", "beautiful", "masterpiece", "legend", "goosebumps", "banger", "awesome",
}
POS_PHRASES = ["piele de gaina", "cea mai buna", "cel mai bun", "pe repeat"]
POS_EMOJI = "❤♥😍🔥👏💯🥰✨🙌💖💪🎶😘💕🤩"
NEG_WORDS = {
    "nasol", "nasoala", "urat", "urata", "prost", "proasta", "slab", "slaba", "groaznic", "groaznica", "oribil",
    "oribila", "penibil", "penibila", "plictisitor", "plictisitoare", "enervant", "dezamagit", "dezamagitoare",
    "dezamagire", "varza", "jale", "scarbos", "cringe", "bad", "worst", "hate", "boring", "trash", "awful",
}
NEG_PHRASES = ["nu-mi place", "nu imi place", "nu mi place", "nu e bun", "nu e frumos", "nu e buna", "nu e frumoasa",
               "don't like", "dont like", "not good"]
NEG_EMOJI = "👎🤮😴💩😒🤢"
# ce cer fanii: cuvintele se cauta fara diacritice, la inceput de cuvant ("concertul", "versurile")
REQUESTS = {
    "Concert / turneu": ("concert", "turneu", "live", "bilet", "festival", "vino la", "veniti la", "tour"),
    "Versuri": ("versuri", "versurile", "lyrics", "textul"),
    "Colaborare": ("colab", "feat", "impreuna cu", "duet", "featuring"),
    "Remix / altă versiune": ("remix", "acustic", "acoustic", "slowed", "sped up", "instrumental", "karaoke", "extended"),
    "Piesă / album nou": ("piesa noua", "album", "urmatoarea piesa", "mai multe piese", "next song", "new song", "cand scoti"),
    "Pe platforme": ("spotify", "apple music", "tiktok", "youtube music", "pe repeat"),
}
STOP = set("""acest aceasta aceste acolo acum adica asta astea asa atat atata atunci avea avem aveti care cand
cat cata cate catre ceea cele celor chiar cine cumva dar daca deci decat despre doar dupa este esti eram fiecare
foarte fost fara inca intr intre mult multa multe mine noi nostru pana pentru poate prea sale sunt suntem toata
toate totul tine unde unei unor unui voastra voi vreau with this that have from your what just like when they
will about there their more been were would could also make really even only into than then them these very""".split())
TIME_RE = re.compile(r"(?<![\d:])(\d{1,2}):([0-5]\d)(?![\d:])")


def mmss(s):
    return f"{s // 60}:{s % 60:02d}"


def plain(text):
    """lowercase, no diacritics: 'Frumoasă' -> 'frumoasa'."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


def sentiment(text):
    """+1 liked, -1 didn't like, 0 neutral."""
    t = plain(text)
    neg = sum(p in t for p in NEG_PHRASES)
    for p in NEG_PHRASES:  # so "nu-mi place" doesn't also count as a positive word
        t = t.replace(p, " ")
    words = re.findall(r"\w+", t)
    score = (sum(w in POS_WORDS for w in words) + sum(p in t for p in POS_PHRASES) + sum(c in POS_EMOJI for c in text)
             - neg - sum(w in NEG_WORDS for w in words) - sum(c in NEG_EMOJI for c in text))
    return (score > 0) - (score < 0)


def timestamps(text, duration):
    secs = {int(m) * 60 + int(s) for m, s in TIME_RE.findall(text)}
    return sorted(s for s in secs if not duration or s <= duration)


def fetch(url, progress=None):
    """progress(mesaj) primeste ce face yt-dlp pe parcurs, ex. 'Downloading comment API JSON page 3 (40/~1403)'."""
    import yt_dlp

    class Log:
        def debug(self, m):
            if progress:
                progress(m)
        info = warning = debug

        def error(self, m):
            pass   # eroarea vine oricum ca exceptie

    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True, "getcomments": True,
            "js_runtimes": {"deno": {}, "node": {}}, "no_color": True, "logger": Log(),
            "extractor_args": {"youtube": {"max_comments": [str(MAX_COMMENTS)], "comment_sort": ["top"]}}}
    for attempt in range(3):   # YouTube da uneori 403 pe pagina de comentarii; la a doua incercare de obicei merge
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as e:
            if "403" not in str(e) or attempt == 2:
                raise
            if progress:
                progress("RETRY")
            time.sleep(3 * (attempt + 1))


def analyze_info(info, bucket=5):
    duration = info.get("duration")
    comments = [{"id": c.get("id") or "", "author": c.get("author") or "", "text": c.get("text") or "",
                 "likes": c.get("like_count") or 0, "mood": sentiment(c.get("text") or ""), "ts": c.get("timestamp"),
                 "reply": c.get("parent") not in (None, "root"), "artist": bool(c.get("author_is_uploader"))}
                for c in info.get("comments") or []]
    for c in comments:
        t = plain(c["text"])
        c["question"] = "?" in c["text"]
        c["asks"] = [k for k, words in REQUESTS.items() if any(re.search(r"\b" + re.escape(w), t) for w in words)]
        c["times"] = timestamps(c["text"], duration)
    moments = {}
    for c in comments:
        for s in timestamps(c["text"], duration):
            m = moments.setdefault(s // bucket * bucket, {"liked": 0, "disliked": 0, "mentions": 0, "examples": []})
            m["mentions"] += 1
            m["liked"] += c["mood"] > 0
            m["disliked"] += c["mood"] < 0
            m["examples"].append(c)
    moment_list = []
    for start, m in sorted(moments.items()):
        m["examples"] = [{"text": e["text"], "likes": e["likes"]}
                         for e in sorted(m["examples"], key=lambda e: -e["likes"])[:3]]
        moment_list.append({"start": start, "label": f"{mmss(start)}–{mmss(start + bucket)}", **m})
    by_likes = sorted(comments, key=lambda c: -c["likes"])
    n = len(comments) or 1
    words = Counter(w for c in comments for w in set(re.findall(r"[a-z]{4,}", plain(c["text"]))) if w not in STOP)
    emoji = Counter(ch for c in comments for ch in set(c["text"]) if ord(ch) > 0x2600 and unicodedata.category(ch) == "So")
    fans = {}
    for c in comments:   # superfanii: cei ale caror comentarii adunate au cele mai multe aprecieri
        if c["author"]:
            f = fans.setdefault(c["author"], {"author": c["author"], "comments": 0, "likes": 0, "best": c})
            f["comments"] += 1; f["likes"] += c["likes"]
            if c["likes"] > f["best"]["likes"]:
                f["best"] = c
    return {
        "title": info.get("title", ""),
        "analyzed": len(comments),
        "total": info.get("comment_count") or len(comments),   # cate arata YouTube; pot fi mai multe decat primim (ascunse, sterse)
        "liked_pct": round(100 * sum(c["mood"] > 0 for c in comments) / n),
        "disliked_pct": round(100 * sum(c["mood"] < 0 for c in comments) / n),
        "moments": moment_list,
        "loved_comments": [c for c in by_likes if c["mood"] > 0][:5],
        "critical_comments": [c for c in by_likes if c["mood"] < 0][:5],
        "questions": [c for c in by_likes if c["question"]][:8],
        "requests": sorted(([k, sum(k in c["asks"] for c in comments)] for k in REQUESTS), key=lambda x: -x[1]),
        "words": words.most_common(14) if words else [],
        "emoji": emoji.most_common(8),
        "superfans": [{**f, "best": f["best"]["text"]} for f in sorted(fans.values(), key=lambda f: (-f["likes"], -f["comments"]))[:5]],
        "comments": by_likes,
        "timeline": timeline(comments),
    }


def timeline(comments):
    """Comentarii pe zi (data aproximativa de la YouTube), cu cate sunt pozitive si critice."""
    days = {}
    for c in comments:
        if c["ts"]:
            d = days.setdefault(time.strftime("%Y-%m-%d", time.gmtime(c["ts"])), {"n": 0, "pos": 0, "neg": 0})
            d["n"] += 1; d["pos"] += c["mood"] > 0; d["neg"] += c["mood"] < 0
    return [{"day": k, **v} for k, v in sorted(days.items())]


def analyze(url):
    return analyze_info(fetch(url))


def report(r):
    print(f"\n{r['title']}")
    print(f"{r['analyzed']} comentarii analizate : "
          f"{r['liked_pct']}% le-a plăcut, {r['disliked_pct']}% nu le-a plăcut, restul neutre.\n")
    print("MOMENTE DIN PIESĂ MENȚIONATE DE FANI")
    for m in r["moments"] or [{"label": "niciun moment menționat", "mentions": 0, "liked": 0, "disliked": 0, "examples": []}]:
        print(f"  {m['label']}: {m['mentions']} mențiuni, {m['liked']} 👍 {m['disliked']} 👎")
        for e in m["examples"][:1]:
            print(f"      „{e['text'][:100]}”")
    for title, key in [("CE LE-A PLĂCUT CEL MAI MULT", "loved_comments"), ("CRITICI", "critical_comments")]:
        print(f"\n{title}")
        for c in r[key] or [{"text": "—", "likes": 0}]:
            print(f"  ({c['likes']} like) {c['text'][:120]}")


def _test():
    assert sentiment("Superbă piesă ❤") == 1
    assert sentiment("Nu-mi place deloc, e slabă") == -1
    assert sentiment("Nu-mi place") == -1  # negation must not count 'place' as positive
    assert sentiment("cine e aici in 2026?") == 0
    assert timestamps("1:10 si 0:28, dar nu 12:345 sau 1:2", 100) == [28, 70]
    assert timestamps("9:59", 120) == []  # beyond video length
    info = {"title": "T", "duration": 200, "comments": [
        {"author": "a", "text": "0:31 frisoane 🔥", "like_count": 10},
        {"author": "b", "text": "0:33 superb", "like_count": 2},
        {"author": "c", "text": "1:40 aici e slab", "like_count": 5},
        {"author": "d", "text": "salut", "like_count": 0},
    ]}
    r = analyze_info(info)
    assert [(m["label"], m["liked"], m["disliked"]) for m in r["moments"]] == [("0:30–0:35", 2, 0), ("1:40–1:45", 0, 1)]
    assert r["moments"][0]["examples"][0]["likes"] == 10
    assert r["liked_pct"] == 50 and r["disliked_pct"] == 25
    assert r["loved_comments"][0]["author"] == "a" and r["critical_comments"][0]["author"] == "c"
    assert analyze_info({"title": "E", "comments": None})["analyzed"] == 0
    assert analyze_info({"title": "E", "comment_count": 9, "comments": []})["total"] == 9
    r2 = analyze_info({"title": "T", "duration": 200, "comments": [
        {"author": "x", "text": "Când faci concert la Cluj? Vreau versurile!", "like_count": 7},
        {"author": "x", "text": "Concertul de aseară a fost superb 🔥🔥", "like_count": 3},
        {"author": "y", "text": "un remix acustic ar fi tare", "like_count": 1},
    ]})
    req = dict(r2["requests"])
    assert req["Concert / turneu"] == 2 and req["Versuri"] == 1 and req["Remix / altă versiune"] == 1 and req["Colaborare"] == 0
    assert [q["author"] for q in r2["questions"]] == ["x"]
    assert r2["superfans"][0] == {"author": "x", "comments": 2, "likes": 10, "best": "Când faci concert la Cluj? Vreau versurile!"}
    tl = timeline([{"ts": 86400 * 3 + 5, "mood": 1}, {"ts": 86400 * 3 + 99, "mood": -1}, {"ts": None, "mood": 0}, {"ts": 86400, "mood": 0}])
    assert tl == [{"day": "1970-01-02", "n": 1, "pos": 0, "neg": 0}, {"day": "1970-01-04", "n": 2, "pos": 1, "neg": 1}], tl
    assert ("🔥", 1) in r2["emoji"] and "concert" in dict(r2["words"])
    report(r)
    print("\nok")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    _test() if sys.argv[1] == "--test" else report(analyze(sys.argv[1]))
