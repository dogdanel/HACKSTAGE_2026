"""Planificator de lansare: calendar invers + checklist (Metadata Vault), fără dependențe și fără I/O.

Un release e un dict JSON-serializabil; site-ul îl salvează cum vrea și îl trece înapoi prin funcțiile de aici:
    r = new_release("Piesa", "2027-03-05", "single")
    r = set_field(r, "isrc", "RO-A1B-27-00001")   # ValueError cu mesaj în română dacă e greșit
    r = complete(r, "pitch")
    timeline(r, today), alerts(r, today), progress(r)
"""
import re
from datetime import date, timedelta

KINDS = ("single", "ep", "album")
LEAD_EXTRA = 7  # EP/album: tot ce e înainte de Ziua Z începe cu o săptămână mai devreme
DUE_SOON = 3

# (id, offset în zile față de Ziua Z, fază, titlu)
MILESTONES = [
    ("upload", -28, "Ingestie & Pitching", "Upload final la distribuitor: WAV 24-bit/44.1kHz+ și copertă 3000x3000"),
    ("pitch", -21, "Ingestie & Pitching", "Pitch editorial Spotify for Artists / Apple Music (cel târziu cu 14 zile înainte)"),
    ("presave", -21, "Ingestie & Pitching", "Activează pre-save-ul după ce ai ISRC/UPC de la distribuitor"),
    ("assets", -14, "Teasing & Content", "Spotify Canvas (3-8s), snippet-uri Reels/TikTok, story-uri cu countdown"),
    ("blast", -7, "Teasing & Content", "Pregătește email/SMS-ul pentru fanii cu pre-save"),
    ("bio", 0, "Ziua Z", "Link-ul piesei în bio"),
    ("artist_pick", 0, "Ziua Z", "Actualizează Artist Pick pe Spotify"),
    ("social", 0, "Ziua Z", "Distribuie lansarea pe toate canalele sociale"),
    ("week1", 7, "Post-lansare", "Cifre săptămâna 1: skip rate, save-to-stream, playlist adds, recenzii"),
    ("secondary", 21, "Post-lansare", "Conținut secundar: lyric video, versiune acustică, behind the scenes"),
    ("report", 28, "Post-lansare", "Raport de performanță și arhivarea datelor"),
]

DISTRIBUTORS = ("DistroKid", "TuneCore", "CD Baby", "Believe", "Altul")
DIST_STATUSES = ("Uploaded", "Delivered", "Scheduled", "Live")


def _gtin_ok(digits):
    """Cifra de control UPC-A / EAN-13: ponderi 3,1,3... de la dreapta, fără cifra de control."""
    body, check = digits[:-1], int(digits[-1])
    s = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - s % 10) % 10 == check


def _choice(options):
    def v(x):
        if x not in options:
            raise ValueError(f"trebuie să fie una din: {', '.join(options)}")
        return x
    return v


def _text(x):
    x = str(x).strip()
    if not x:
        raise ValueError("nu poate fi gol")
    return x


def _names(x):
    x = [str(n).strip() for n in ([x] if isinstance(x, str) else x) if str(n).strip()]
    if not x:
        raise ValueError("adaugă cel puțin un nume")
    return x


def _bool(x):
    if not isinstance(x, bool):
        raise ValueError("trebuie să fie da/nu (true/false)")
    return x


def _isrc(x):
    s = re.sub(r"[-\s]", "", str(x)).upper()
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}\d{7}", s):
        raise ValueError("ISRC invalid, formatul e CC-XXX-YY-NNNNN (ex. RO-A1B-27-00001)")
    return f"{s[:2]}-{s[2:5]}-{s[5:7]}-{s[7:]}"


def _upc(x):
    s = re.sub(r"[-\s]", "", str(x))
    if not re.fullmatch(r"\d{12,13}", s) or not _gtin_ok(s):
        raise ValueError("UPC/EAN invalid: 12 sau 13 cifre, cu cifra de control corectă")
    return s


def _iswc(x):
    s = re.sub(r"[-.\s]", "", str(x)).upper()
    if not re.fullmatch(r"T\d{10}", s):
        raise ValueError("ISWC invalid, formatul e T-123.456.789-C")
    d = [int(c) for c in s[1:]]
    if (10 - (1 + sum(i * n for i, n in enumerate(d[:9], 1))) % 10) % 10 != d[9]:
        raise ValueError("ISWC invalid: cifra de control nu se potrivește")
    return f"T-{s[1:4]}.{s[4:7]}.{s[7:10]}-{s[10]}"


def _splits(x):
    if not isinstance(x, dict) or not x:
        raise ValueError("split-urile sunt {nume: procent}")
    clean = {str(k).strip(): float(v) for k, v in x.items()}
    if any(v <= 0 for v in clean.values()) or abs(sum(clean.values()) - 100) > 0.01:
        raise ValueError(f"procentele trebuie să fie pozitive și să însumeze 100 (acum {sum(clean.values()):g})")
    return clean


def _cover(x):
    w, h, fmt = int(x["width"]), int(x["height"]), str(x["format"]).lower().lstrip(".")
    if fmt not in ("jpg", "jpeg", "png"):
        raise ValueError("coperta trebuie să fie JPG sau PNG")
    if w != h or w < 3000:
        raise ValueError(f"coperta trebuie să fie pătrată, minim 3000x3000 px (acum {w}x{h})")
    return {"width": w, "height": h, "format": fmt}


def _url(*hosts):
    """Link https; cu hosts, doar de pe acele domenii (sau subdomenii, ex. music.amazon.de)."""
    def v(x):
        m = re.fullmatch(r"https://([^/\s?#]+)(?:[/?#]\S*)?", str(x).strip())
        host = m and m.group(1).lower()
        if not host or (hosts and not any(host == h or host.endswith("." + h) for h in hosts)):
            raise ValueError("link invalid" + (f": trebuie să fie de pe {', '.join(hosts)}" if hosts else
                                               ", trebuie să înceapă cu https://"))
        return str(x).strip()
    return v


def _pattern(regex, what):
    def v(x):
        x = str(x).strip()
        if not re.fullmatch(regex, x):
            raise ValueError(f"{what} invalid")
        return x
    return v


# (key, categorie, obligatoriu, validator). Un câmp obligatoriu e „gata” când are o valoare validă (bool: True).
FIELDS = [
    ("distributor", "Distribuitor", True, _choice(DISTRIBUTORS)),
    ("distributor_status", "Distribuitor", True, _choice(DIST_STATUSES)),
    ("isrc", "Coduri", True, _isrc),
    ("upc", "Coduri", True, _upc),
    ("iswc", "Coduri", False, _iswc),
    ("title", "Metadate & credits", True, _text),
    ("featuring", "Metadate & credits", False, _names),
    ("composers", "Metadate & credits", True, _names),
    ("lyricists", "Metadate & credits", True, _names),
    ("producers", "Metadate & credits", True, _names),
    ("splits", "Metadate & credits", True, _splits),
    ("explicit", "Metadate & credits", False, _bool),
    ("genre", "Metadate & credits", True, _text),
    ("language", "Metadate & credits", True, _text),
    ("cover", "Asset-uri", True, _cover),
    ("ucmr_ada", "Drepturi", True, _bool),
    ("credidam", "Drepturi", False, _bool),
    ("content_id", "Drepturi", False, _bool),
    ("uncleared_samples", "Drepturi", False, _bool),
    ("artist", "Smart link", False, _text),
    ("cover_url", "Smart link", False, _url()),
    ("preview_url", "Smart link", False, _url()),  # 15-30s încărcate de artist, pentru pagina de pre-save
    ("presave_spotify", "Smart link", False, _url()),  # link-ul de pre-save de la distribuitor
    ("presave_apple", "Smart link", False, _url("music.apple.com")),
    ("spotify", "Smart link", False, _url("open.spotify.com")),
    ("apple_music", "Smart link", False, _url("music.apple.com")),
    ("youtube_music", "Smart link", False, _url("music.youtube.com")),
    ("deezer", "Smart link", False, _url("deezer.com", "deezer.page.link")),
    ("tidal", "Smart link", False, _url("tidal.com")),
    ("amazon_music", "Smart link", False, _url("music.amazon.com", "music.amazon.de", "music.amazon.co.uk")),
    ("meta_pixel", "Smart link", False, _pattern(r"\d{15,16}", "Meta Pixel ID")),
    ("tiktok_pixel", "Smart link", False, _pattern(r"[A-Z0-9]{20}", "TikTok Pixel ID")),
    ("google_analytics", "Smart link", False, _pattern(r"G-[A-Z0-9]{6,12}", "Google Analytics ID (G-...)")),
]
_FIELD = {k: (cat, req, v) for k, cat, req, v in FIELDS}


def _day(d):
    return d if isinstance(d, date) else date.fromisoformat(d)


def new_release(title, release_date, kind="single"):
    if kind not in KINDS:
        raise ValueError(f"tipul lansării trebuie să fie: {', '.join(KINDS)}")
    return {"title": _text(title), "date": _day(release_date).isoformat(), "kind": kind, "done": [],
            "vault": {"title": _text(title)}}


def complete(release, task_id, done=True):
    if task_id not in {m[0] for m in MILESTONES}:
        raise ValueError(f"task necunoscut: {task_id}")
    rest = [t for t in release["done"] if t != task_id]
    return {**release, "done": rest + [task_id] if done else rest}


def set_field(release, key, value):
    """value=None șterge câmpul."""
    if key not in _FIELD:
        raise ValueError(f"câmp necunoscut: {key}")
    vault = dict(release["vault"])
    if value is None:
        vault.pop(key, None)
    else:
        try:
            vault[key] = _FIELD[key][2](value)
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"{key}: {e}") from None
    return {**release, "vault": vault}


def timeline(release, today):
    z, today, done = _day(release["date"]), _day(today), set(release["done"])
    lead = LEAD_EXTRA if release["kind"] != "single" else 0
    out = []
    for tid, off, phase, title in MILESTONES:
        due = z + timedelta(days=off - (lead if off < 0 else 0))
        left = (due - today).days
        status = ("done" if tid in done else "overdue" if left < 0 else "due_soon" if left <= DUE_SOON
                  else "upcoming")
        out.append({"id": tid, "phase": phase, "title": title, "due": due.isoformat(), "status": status})
    return sorted(out, key=lambda t: t["due"])


def checklist(release):
    """Câmpurile vault-ului, grupate pentru afișare: [{key, category, required, value}]."""
    return [{"key": k, "category": cat, "required": req, "value": release["vault"].get(k)}
            for k, cat, req, _ in FIELDS]


def _filled(v):
    return v not in (None, "", False, [], {})


def progress(release):
    req = [k for k, _, r, _ in FIELDS if r]
    score = sum(_filled(release["vault"].get(k)) for k in req) + len(set(release["done"]))
    pct = round(100 * score / (len(req) + len(MILESTONES)))
    return min(pct, 99) if release["vault"].get("uncleared_samples") else pct


def alerts(release, today):
    left = (_day(release["date"]) - _day(today)).days
    v, out = release["vault"], []
    if left <= 10 and v.get("distributor_status") not in ("Scheduled", "Live"):
        out.append({"level": "red", "msg": f"Mai sunt {left} zile și piesa nu e Scheduled/Live la distribuitor"})
    if v.get("uncleared_samples"):
        out.append({"level": "red", "msg": "Piesa conține sample-uri necurățate: nu lansa până nu le clarifici"})
    if left <= 14 and "pitch" not in release["done"]:
        out.append({"level": "warn", "msg": "Pitch-ul editorial nu e trimis: fără el pierzi Release Radar"})
    late = [t["title"] for t in timeline(release, today) if t["status"] == "overdue"]
    if late:
        out.append({"level": "warn", "msg": f"{len(late)} task-uri întârziate: " + "; ".join(late)})
    return out
