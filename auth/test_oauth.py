"""Self-check fără rețea: python test_oauth.py"""
import base64
import os
from urllib.parse import parse_qs, urlparse

import oauth
from oauth import AuthError, access_token, finish, pkce_challenge, refresh, start

REDIRECT = "http://127.0.0.1:8050/callback/"


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except AuthError as e:
        return str(e)
    return None


def main():
    for k in ("SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET", "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET",
              "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"):
        os.environ.pop(k, None)
    assert "SPOTIFY_CLIENT_ID" in raises(start, "spotify", REDIRECT)  # fără chei: mesaj clar
    assert raises(start, "napster", REDIRECT)
    os.environ.update(SPOTIFY_CLIENT_ID="sid", SPOTIFY_CLIENT_SECRET="ssec", TIKTOK_CLIENT_KEY="tkey",
                      TIKTOK_CLIENT_SECRET="tsec", GOOGLE_CLIENT_ID="gid", GOOGLE_CLIENT_SECRET="gsec")

    # vectorul de test din RFC 7636, anexa B
    assert pkce_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"

    calls = []

    def fake_post(url, data, headers):
        calls.append((url, data, headers))
        if data.get("code") == "rau":
            return 400, {"error": "invalid_grant", "error_description": "Invalid authorization code"}
        body = {"access_token": f"acc{len(calls)}", "expires_in": 3600, "scope": "x"}
        if data["grant_type"] == "authorization_code":
            body["refresh_token"] = "ref1"
        if "tiktok" in url:
            body["open_id"] = "tt-user"
        return 200, body
    oauth.http_post = fake_post

    # Spotify: PKCE + Basic auth, scope-uri cu spațiu
    url, pend = start("spotify", REDIRECT + "spotify", now=1000)
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert url.startswith("https://accounts.spotify.com/authorize?")
    assert q["client_id"] == "sid" and q["response_type"] == "code" and q["state"] == pend["state"]
    assert q["code_challenge"] == pkce_challenge(pend["verifier"]) and q["code_challenge_method"] == "S256"
    assert q["scope"] == "user-read-email user-read-private" and "verifier" not in url
    t = finish(pend, {"code": "c1", "state": pend["state"]}, now=1010)
    u, data, headers = calls[-1]
    assert u == "https://accounts.spotify.com/api/token" and data["code_verifier"] == pend["verifier"]
    assert headers["Authorization"] == "Basic " + base64.b64encode(b"sid:ssec").decode() and "client_secret" not in data
    assert t["access_token"] == "acc1" and t["refresh_token"] == "ref1" and t["expires_at"] == 4610

    # TikTok: client_key, scope-uri cu virgulă, fără PKCE, secretul în corp
    url, pend = start("tiktok", REDIRECT + "tiktok")
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert q["client_key"] == "tkey" and q["scope"] == "user.info.basic,video.upload" and "code_challenge" not in q
    t = finish(pend, {"code": "c2", "state": pend["state"]})
    _, data, headers = calls[-1]
    assert data["client_key"] == "tkey" and data["client_secret"] == "tsec" and "code_verifier" not in data
    assert t["open_id"] == "tt-user" and not headers

    # YouTube Music = Google: offline + consent ca să primim refresh_token
    url, pend = start("youtube_music", REDIRECT + "youtube_music")
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert q["access_type"] == "offline" and q["prompt"] == "consent" and "youtube.readonly" in q["scope"]

    # callback-uri greșite
    assert "nu se potrivește" in raises(finish, pend, {"code": "c", "state": "altul"})
    assert raises(finish, None, {"code": "c", "state": "x"})
    assert "anulată" in raises(finish, pend, {"error": "access_denied", "state": pend["state"]})
    assert "prea mult" in raises(finish, {**pend, "created": 0}, {"code": "c", "state": pend["state"]}, now=10_000)
    assert "Invalid authorization code" in raises(finish, pend, {"code": "rau", "state": pend["state"]})

    # reîmprospătare: păstrează refresh_token-ul vechi dacă platforma nu trimite altul
    t = finish(pend, {"code": "c3", "state": pend["state"]}, now=0)
    tok, same = access_token(t, now=100)
    assert tok == t["access_token"] and same is t
    tok, new = access_token(t, now=3590)  # expiră în <60 s
    assert tok != t["access_token"] and new["refresh_token"] == "ref1" and calls[-1][1]["grant_type"] == "refresh_token"
    assert "din nou" in raises(refresh, {**t, "refresh_token": None})
    print("OK")


if __name__ == "__main__":
    main()
