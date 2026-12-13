"""Self-check pentru Lansare + smart link: python test_releases.py (nu atinge data/lansari.json)."""
import os, tempfile
import monitor as m

m.RELEASES = os.path.join(tempfile.mkdtemp(), "lansari.json")
m.TIKTOK = os.path.join(tempfile.mkdtemp(), "tiktok.json")   # nu atinge nici contul TikTok real
rs = m.change_release({"action": "new", "title": "Absența Ta", "date": "2099-03-05"})
rid = rs[0]["id"]
try:
    m.change_release({"action": "field", "id": rid, "key": "isrc", "value": "gresit"})
    raise AssertionError("ISRC gresit trebuia refuzat")
except ValueError as e:
    assert "ISRC" in str(e)
rs = m.change_release({"action": "field", "id": rid, "key": "artist", "value": "VESCAN"})
assert rs[0]["slug"] == "vescan/absenta-ta"
rs = m.change_release({"action": "field", "id": rid, "key": "artist", "value": "Altcineva"})
assert rs[0]["slug"] == "vescan/absenta-ta"   # link-ul dat fanilor nu se schimba
rs = m.change_release({"action": "task", "id": rid, "task": "pitch", "done": True})
assert m.release_view(rs[0])["progress"] > 0 and "pitch" in rs[0]["done"]
assert "Anunță-mă" in m.smart_page(rs[0], "instagram")
assert "<script>alert" not in m.smart_page({**rs[0], "title": "<script>alert(1)</script>"}, None)
assert m.change_release({"action": "delete", "id": rid}) == []
# Lansare automata: campurile din fisier
f = m.auto_fields({"tags": {"artist": "VESCAN", "title": "Absența Ta", "tsrc": "ROA1B2700001", "composer": "Ana, Ion"},
                   "cover": {"width": 3000, "height": 3000, "format": "jpg"}}, "x.mp3")
assert f["artist"] == "VESCAN" and f["isrc"] == "ROA1B2700001" and f["composers"] == ["Ana", "Ion"] and f["cover"]["width"] == 3000
assert m.auto_fields({"tags": {}}, "C:/x/Smiley - Vals.mp3") == {"title": "Vals", "artist": "Smiley"}
assert m.auto_fields({"tags": {}}, "fara_artist.wav") == {"title": "fara_artist"}

import shutil, subprocess, time
if shutil.which("ffmpeg"):   # fisier adevarat cu taguri si coperta; monitorul si Studio inlocuite
    d = tempfile.mkdtemp()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=1000x1000", "-frames:v", "1", d + "/c.jpg"], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-t", "2", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-i", d + "/c.jpg",
                    "-map", "0:a", "-map", "1:v", "-c:v", "copy", "-disposition:v", "attached_pic", "-id3v2_version", "3",
                    "-metadata", "artist=VESCAN", "-metadata", "title=Auto Test", "-metadata", "TSRC=gresit", d + "/p.mp3"], check=True)
    calls = []
    m.add_song = lambda path, a, t, src=None: calls.append(("monitor", a, t, os.path.isfile(path)))
    def fake_studio(url, start, momente, data, upload):
        calls.append(("studio", upload["name"], data, upload["cover"][:2] == b"\xff\xd8"))
        m.studio_job.update(running=False, ok=True, dir="VESCAN - Auto Test")
    m.run_studio = fake_studio
    rs = m.auto_release(d + "/p.mp3", "p.mp3", "2099-03-05", "single")
    r = rs[-1]
    assert r["vault"]["artist"] == "VESCAN" and r["slug"] == "vescan/auto-test" and r["vault"]["title"] == "Auto Test"
    assert any(s.startswith("isrc") for s in r["auto"]["skipped"]) and any(s.startswith("cover") for s in r["auto"]["skipped"])
    for _ in range(100):
        r = next(x for x in m.load_releases() if x["id"] == r["id"])
        if r["auto"]["studio"] not in ("asteapta", "lucreaza"):
            break
        time.sleep(0.1)
    assert r["auto"]["studio"] == "gata" and "assets" in r["done"] and r["studio_dir"] == "VESCAN - Auto Test", r
    assert r["auto"]["tiktok"] == "neconectat", r
    assert calls == [("monitor", "VESCAN", "Auto Test", True), ("studio", "VESCAN - Auto Test", "05.03", True)], calls
    assert not os.path.exists(d + "/p.mp3")   # fisierul urcat nu ramane pe disc
else:
    print("(fara ffmpeg: sar testul cu fisier)")

# TikTok: ciorna in inbox, cu reteaua inlocuita
import json, time as _t
tt = tempfile.mkdtemp()
m.STUDIO_OUT = tt
os.makedirs(os.path.join(tt, "Piesa"))
with open(os.path.join(tt, "Piesa", "ugc.mp4"), "wb") as fh:
    fh.write(b"x" * 1234)
with open(m.TIKTOK, "w") as fh:
    json.dump({"provider": "tiktok", "access_token": "TOK", "refresh_token": "R", "expires_at": _t.time() + 3600}, fh)
sent = []
def fake_http(method, url, body, headers):
    sent.append((method, url, body, headers))
    if method == "POST":
        return 200, {"data": {"upload_url": "https://upload.example/u", "publish_id": "p1"}, "error": {"code": "ok"}}
    return 201, {}
m.tiktok_http = fake_http
assert m.release_to_tiktok("Piesa") == "ciorna"
init = json.loads(sent[0][2])["source_info"]
assert sent[0][3]["Authorization"] == "Bearer TOK" and init == {"source": "FILE_UPLOAD", "video_size": 1234, "chunk_size": 1234, "total_chunk_count": 1}
assert sent[1][0] == "PUT" and sent[1][1] == "https://upload.example/u" and len(sent[1][2]) == 1234
assert sent[1][3]["Content-Range"] == "bytes 0-1233/1234" and sent[1][3]["Content-Type"] == "video/mp4"
m.tiktok_http = lambda *a: (401, {"error": {"code": "access_token_invalid", "message": "token expirat"}})
assert m.release_to_tiktok("Piesa") == "eroare: TikTok a refuzat clipul: token expirat"
assert m.release_to_tiktok("Lipsa").startswith("eroare: Studio nu a facut")
os.remove(m.TIKTOK)
assert m.release_to_tiktok("Piesa") == "neconectat"
print("ok")
