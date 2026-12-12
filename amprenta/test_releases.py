"""Self-check pentru Lansare + smart link: python test_releases.py (nu atinge data/lansari.json)."""
import os, tempfile
import monitor as m

m.RELEASES = os.path.join(tempfile.mkdtemp(), "lansari.json")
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
print("ok")
