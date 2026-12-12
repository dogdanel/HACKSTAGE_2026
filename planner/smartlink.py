"""Smart link-ul lansării: aceeași adresă (app.ro/artist/piesa) e pagină de pre-save până în Ziua Z, apoi pagină de ascultare.

Link-urile se completează în vault cu planner.set_field (spotify, apple_music, presave_spotify, cover_url...).
Site-ul randează ce întoarce page(); click-urile și emailurile fanilor se salvează tot în dict-ul release-ului:
    r = reserve_slug(r, taken=slug-urile deja folosite)
    page(r, today)                       -> {mode: "soon"|"presave"|"live", buttons, ...}
    r = add_fan(r, email, consent, today)
    r = track_click(r, "spotify", country="RO", source="instagram")
"""
import re
import unicodedata

from planner import _day

# (cheie în vault, etichetă buton); ordinea = ordinea butoanelor pe pagină
LISTEN = [("spotify", "Spotify"), ("apple_music", "Apple Music"), ("youtube_music", "YouTube Music"),
          ("deezer", "Deezer"), ("tidal", "Tidal"), ("amazon_music", "Amazon Music")]
PRESAVE = [("presave_spotify", "Pre-Save pe Spotify"), ("presave_apple", "Pre-Add pe Apple Music")]
PIXELS = ("meta_pixel", "tiktok_pixel", "google_analytics")


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()  # ș -> s, ă -> a
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "piesa"


def reserve_slug(release, taken=()):
    """Rezervă artist/piesa; dacă e luat, artist/piesa-2, -3... Cere câmpul artist din vault."""
    if "artist" not in release["vault"]:
        raise ValueError("completează întâi numele artistului (câmpul artist)")
    base = f"{slugify(release['vault']['artist'])}/{slugify(release['title'])}"
    taken, slug, n = set(taken) - {release.get("slug")}, base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    return {**release, "slug": slug}


def page(release, today):
    """Ce afișează pagina azi. presave apare doar după ce distribuitorul a dat ISRC/UPC și există link de pre-save."""
    v = release["vault"]
    live = _day(today) >= _day(release["date"])
    presave = [{"platform": k, "label": l, "url": v[k]} for k, l in PRESAVE if k in v]
    if live:
        mode, buttons = "live", [{"platform": k, "label": l, "url": v[k]} for k, l in LISTEN if k in v]
    elif presave and ("isrc" in v or "upc" in v):
        mode, buttons = "presave", presave
    else:
        mode, buttons = "soon", []
    return {
        "slug": release.get("slug"), "artist": v.get("artist"), "title": release["title"],
        "cover_url": v.get("cover_url"), "release_date": release["date"], "mode": mode, "buttons": buttons,
        "preview_url": v.get("preview_url") if mode == "presave" else None,
        "collect_email": mode != "live",  # „anunță-mă la lansare”
        "pixels": {k: v[k] for k in PIXELS if k in v},
    }


def add_fan(release, email, consent, today):
    """Emailul se păstrează doar cu acord GDPR explicit; reținem și data acordului, ca dovadă."""
    if consent is not True:
        raise ValueError("fără acordul fanului (GDPR) nu putem salva emailul")
    email = str(email).strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", email):
        raise ValueError("adresa de email nu e validă")
    fans = release.get("fans", [])
    if any(f["email"] == email for f in fans):
        return release
    return {**release, "fans": fans + [{"email": email, "consent_at": _day(today).isoformat()}]}


def track_click(release, platform, country=None, source=None):
    """Numără un click pe un buton. shortcut: contoare în dict-ul release-ului, la trafic mare -> tabel de evenimente."""
    if platform not in {k for k, _ in LISTEN + PRESAVE}:
        raise ValueError(f"platformă necunoscută: {platform}")
    old = release.get("clicks", {})
    clicks = {dim: dict(old.get(dim, {})) for dim in ("platform", "country", "source")}
    for dim, key in (("platform", platform), ("country", country), ("source", source)):
        if key:
            clicks[dim][key] = clicks[dim].get(key, 0) + 1
    return {**release, "clicks": clicks}


def stats(release):
    clicks = release.get("clicks", {})
    return {"total_clicks": sum(clicks.get("platform", {}).values()), "fans": len(release.get("fans", [])),
            **{dim: dict(sorted(clicks.get(dim, {}).items(), key=lambda kv: -kv[1]))
               for dim in ("platform", "country", "source")}}
