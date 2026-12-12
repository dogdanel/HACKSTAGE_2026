"""Fan Pulse: what fans say about a YouTube video, and which moments they liked or didn't.

Usage: python fanpulse.py <youtube url>
       python fanpulse.py --test
Needs: pip install yt-dlp   (comments are read the same way the YouTube page shows them; no API key)
"""
import re
import sys
import time
import unicodedata

MAX_COMMENTS = 500  # shortcut: top 500 comments (~45s); raise it for a full pass on big videos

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


def fetch(url):
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True, "getcomments": True,
            "js_runtimes": {"deno": {}, "node": {}}, "no_color": True,
            "extractor_args": {"youtube": {"max_comments": [str(MAX_COMMENTS)], "comment_sort": ["top"]}}}
    for attempt in range(3):   # YouTube da uneori 403 pe pagina de comentarii; la a doua incercare de obicei merge
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as e:
            if "403" not in str(e) or attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


def analyze_info(info, bucket=5):
    duration = info.get("duration")
    comments = [{"author": c.get("author") or "", "text": c.get("text") or "", "likes": c.get("like_count") or 0,
                 "mood": sentiment(c.get("text") or "")} for c in info.get("comments") or []]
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
    return {
        "title": info.get("title", ""),
        "analyzed": len(comments),
        "liked_pct": round(100 * sum(c["mood"] > 0 for c in comments) / n),
        "disliked_pct": round(100 * sum(c["mood"] < 0 for c in comments) / n),
        "moments": moment_list,
        "loved_comments": [c for c in by_likes if c["mood"] > 0][:5],
        "critical_comments": [c for c in by_likes if c["mood"] < 0][:5],
    }


def analyze(url):
    return analyze_info(fetch(url))


def report(r):
    print(f"\n{r['title']}")
    print(f"{r['analyzed']} comentarii analizate (cele mai apreciate): "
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
    report(r)
    print("\nok")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    _test() if sys.argv[1] == "--test" else report(analyze(sys.argv[1]))
