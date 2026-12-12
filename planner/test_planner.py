"""Self-check: python test_planner.py"""
import json

from planner import MILESTONES, alerts, checklist, complete, new_release, progress, set_field, timeline
from smartlink import add_fan, page, reserve_slug, stats, track_click


def raises(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return True
    return False


def main():
    r = new_release("Piesa", "2027-03-05")
    due = {t["id"]: t["due"] for t in timeline(r, "2027-01-01")}
    assert due["upload"] == "2027-02-05" and due["bio"] == "2027-03-05" and due["report"] == "2027-04-02", due
    album = {t["id"]: t["due"] for t in timeline(new_release("A", "2027-03-05", "album"), "2027-01-01")}
    assert album["upload"] == "2027-01-29" and album["bio"] == "2027-03-05" and album["week1"] == "2027-03-12"

    st = {t["id"]: t["status"] for t in timeline(complete(r, "upload"), "2027-02-13")}
    assert st["upload"] == "done" and st["pitch"] == "overdue" and st["presave"] == "overdue", st
    assert st["assets"] == "upcoming" and timeline(r, "2027-02-17")[3]["status"] == "due_soon"

    # coduri: normalizare + cifre de control
    assert set_field(r, "isrc", "ro a1b 27 00001")["vault"]["isrc"] == "RO-A1B-27-00001"
    assert raises(set_field, r, "isrc", "RO-A1B-27-001")
    assert set_field(r, "upc", "036000291452")["vault"]["upc"] == "036000291452"
    assert set_field(r, "upc", "4006381333931")["vault"]["upc"] == "4006381333931"
    assert raises(set_field, r, "upc", "036000291453")
    assert set_field(r, "iswc", "T-034.524.680-1")["vault"]["iswc"] == "T-034.524.680-1"
    assert raises(set_field, r, "iswc", "T-034.524.680-2")
    assert raises(set_field, r, "splits", {"Ana": 50, "Ion": 40})
    assert raises(set_field, r, "cover", {"width": 2000, "height": 2000, "format": "jpg"})
    assert raises(set_field, r, "cover", {"width": 3000, "height": 3000, "format": "gif"})
    assert raises(set_field, r, "distributor", "Spotify") and raises(set_field, r, "nimic", 1)

    # alerte
    msgs = lambda rel, day: [a["level"] for a in alerts(rel, day)]
    assert "red" in msgs(r, "2027-02-23")  # T-10, fără Scheduled
    assert "red" not in msgs(set_field(complete(r, "pitch"), "distributor_status", "Scheduled"), "2027-02-23")
    assert msgs(r, "2027-01-01") == []

    # progres
    p0 = progress(r)
    full = r
    for k, v in [("distributor", "DistroKid"), ("distributor_status", "Live"), ("isrc", "RO-A1B-27-00001"),
                 ("upc", "036000291452"), ("composers", ["Ana"]), ("lyricists", "Ana"), ("producers", ["Ion"]),
                 ("splits", {"Ana": 60, "Ion": 40}), ("genre", "Pop"), ("language", "ro"),
                 ("cover", {"width": 3000, "height": 3000, "format": "png"}), ("ucmr_ada", True)]:
        full = set_field(full, k, v)
    assert p0 < progress(full) < 100
    for m in MILESTONES:
        full = complete(full, m[0])
    assert progress(full) == 100
    assert progress(set_field(full, "uncleared_samples", True)) == 99
    assert progress(complete(full, "report", done=False)) < 100

    assert json.loads(json.dumps(full)) == full  # site-ul îl poate salva ca JSON
    assert len(checklist(full)) > 10 and r["vault"] == {"title": "Piesa"}  # funcțiile nu modifică originalul
    smart_link()
    print("OK")


def smart_link():
    r = new_release("Vară în București", "2027-03-05")
    assert raises(reserve_slug, r)  # fără artist
    r = set_field(r, "artist", "Ana Mă")
    assert reserve_slug(r)["slug"] == "ana-ma/vara-in-bucuresti"
    r = reserve_slug(r, taken={"ana-ma/vara-in-bucuresti", "ana-ma/vara-in-bucuresti-2"})
    assert r["slug"] == "ana-ma/vara-in-bucuresti-3"
    assert raises(set_field, r, "spotify", "https://music.apple.com/ro/album/1") and raises(set_field, r, "youtube_music", "http://music.youtube.com/x")
    assert raises(set_field, r, "presave_apple", "https://music.apple.com/x") and raises(set_field, r, "apple_music", "https://music.apple.com/x")
    assert raises(set_field, r, "meta_pixel", "abc")

    assert page(r, "2027-02-01")["mode"] == "soon"
    r = set_field(r, "presave_spotify", "https://distrokid.com/hyperfollow/ana/vara")
    assert page(r, "2027-02-01")["mode"] == "soon"  # încă fără ISRC/UPC
    for k, v in [("isrc", "RO-A1B-27-00001"), ("preview_url", "https://cdn.app.ro/p.mp3"), ("meta_pixel", "1234567890123456"),
                 ("spotify", "https://open.spotify.com/track/abc"), ("youtube_music", "https://music.youtube.com/watch?v=abc")]:
        r = set_field(r, k, v)
    pre = page(r, "2027-03-04")
    assert pre["mode"] == "presave" and [b["platform"] for b in pre["buttons"]] == ["presave_spotify"]
    assert pre["preview_url"] and pre["collect_email"] and pre["pixels"] == {"meta_pixel": "1234567890123456"}
    live = page(r, "2027-03-05")  # schimbarea automată la 00:00 în Ziua Z
    assert live["mode"] == "live" and [b["platform"] for b in live["buttons"]] == ["spotify", "youtube_music"]
    assert live["preview_url"] is None and not live["collect_email"]

    assert raises(add_fan, r, "fan@x.ro", False, "2027-02-01") and raises(add_fan, r, "nu-e-email", True, "2027-02-01")
    r = add_fan(add_fan(r, "Fan@X.ro", True, "2027-02-01"), "fan@x.ro ", True, "2027-02-02")
    assert r["fans"] == [{"email": "fan@x.ro", "consent_at": "2027-02-01"}]

    r = track_click(track_click(track_click(r, "spotify", "RO", "instagram"), "spotify", "MD"), "youtube_music", "RO")
    assert raises(track_click, r, "napster")
    s = stats(r)
    assert s["total_clicks"] == 3 and s["fans"] == 1 and list(s["platform"]) == ["spotify", "youtube_music"]
    assert s["country"] == {"RO": 2, "MD": 1} and s["source"] == {"instagram": 1}
    assert json.loads(json.dumps(r)) == r


if __name__ == "__main__":
    main()
