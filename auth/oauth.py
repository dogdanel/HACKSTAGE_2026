"""Conectarea artistului cu TikTok, Spotify și YouTube Music (OAuth 2.0, authorization code), doar stdlib.

Cheile aplicațiilor vin din variabile de mediu, niciodată din cod (vezi README.md). Fluxul, pentru orice platformă:
    url, pending = start("spotify", redirect_uri)    # serverul ține `pending` (ex. în sesiune) și trimite userul la url
    tokens = finish(pending, query_din_callback)      # verifică state-ul, schimbă codul pe token-uri
    access = access_token(tokens)                     # reîmprospătează singur token-ul expirat
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

PENDING_SEC = 600  # cât are userul să termine login-ul
EARLY_REFRESH = 60  # reîmprospătăm cu un minut înainte să expire

PROVIDERS = {
    "spotify": {
        "name": "Spotify",
        "authorize": "https://accounts.spotify.com/authorize",
        "token": "https://accounts.spotify.com/api/token",
        "env": ("SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET"),
        "id_param": "client_id",
        "scopes": ["user-read-email", "user-read-private"],
        "scope_sep": " ",
        "pkce": True,
        "basic_auth": True,  # Spotify vrea id:secret în header-ul Authorization
        "extra": {},
    },
    "tiktok": {
        "name": "TikTok",
        "authorize": "https://www.tiktok.com/v2/auth/authorize/",
        "token": "https://open.tiktokapis.com/v2/oauth/token/",
        "env": ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"),
        "id_param": "client_key",  # TikTok îi zice client_key, nu client_id
        "scopes": ["user.info.basic", "video.upload"],  # video.upload: clipul Studio ajunge ciorna in inboxul TikTok
        "scope_sep": ",",
        "pkce": False,  # Login Kit pentru web folosește client_secret pe server, fără PKCE
        "basic_auth": False,
        "extra": {},
    },
    # YouTube Music nu are API sau login separat: e contul Google cu permisiunea de YouTube.
    "youtube_music": {
        "name": "YouTube Music",
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "env": ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"),
        "id_param": "client_id",
        "scopes": ["https://www.googleapis.com/auth/youtube.readonly"],
        "scope_sep": " ",
        "pkce": True,
        "basic_auth": False,
        "extra": {"access_type": "offline", "prompt": "consent"},  # altfel Google nu dă refresh_token
    },
}


class AuthError(Exception):
    """Mesajul e pentru artist, în română."""


def _provider(name):
    if name not in PROVIDERS:
        raise AuthError(f"platformă necunoscută: {name}")
    return PROVIDERS[name]


def _credentials(p):
    cid, secret = (os.environ.get(k, "").strip() for k in p["env"])
    if not cid or not secret:
        raise AuthError(f"{p['name']} nu e configurat: lipsesc {' și '.join(p['env'])} pe server")
    return cid, secret


def pkce_challenge(verifier):
    """S256 din RFC 7636: base64url(sha256(verifier)) fără '='."""
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def start(provider, redirect_uri, now=None):
    """→ (url de login, pending). `pending` se păstrează pe server până vine callback-ul; nu se trimite în browser."""
    p = _provider(provider)
    cid, _ = _credentials(p)
    pending = {"provider": provider, "state": secrets.token_urlsafe(32), "redirect_uri": redirect_uri,
               "created": now if now is not None else time.time()}
    params = {p["id_param"]: cid, "response_type": "code", "redirect_uri": redirect_uri,
              "scope": p["scope_sep"].join(p["scopes"]), "state": pending["state"], **p["extra"]}
    if p["pkce"]:
        pending["verifier"] = secrets.token_urlsafe(64)  # 86 caractere, în intervalul 43-128
        params.update(code_challenge=pkce_challenge(pending["verifier"]), code_challenge_method="S256")
    return f"{p['authorize']}?{urllib.parse.urlencode(params)}", pending


def http_post(url, data, headers):
    """POST form-urlencoded → (status, json). Separat ca testele să-l poată înlocui."""
    req = urllib.request.Request(url, urllib.parse.urlencode(data).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded", **headers})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:  # 400/401 au tot JSON cu motivul
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, TimeoutError) as e:
        raise AuthError(f"nu pot contacta serverul de login: {e}") from None


def _token_request(provider, data):
    p = _provider(provider)
    cid, secret = _credentials(p)
    headers = {}
    if p["basic_auth"]:
        headers["Authorization"] = "Basic " + base64.b64encode(f"{cid}:{secret}".encode()).decode()
    else:
        data = {**data, p["id_param"]: cid, "client_secret": secret}
    status, body = http_post(p["token"], data, headers)
    if status != 200 or "access_token" not in body:
        why = body.get("error_description") or body.get("error") or f"HTTP {status}"
        raise AuthError(f"{p['name']} a refuzat conectarea: {why}")
    return body


def _tokens(provider, body, old=None, now=None):
    now = now if now is not None else time.time()
    t = {
        "provider": provider,
        "access_token": body["access_token"],
        # unele platforme nu trimit refresh_token la reîmprospătare: îl păstrăm pe cel vechi
        "refresh_token": body.get("refresh_token") or (old or {}).get("refresh_token"),
        "expires_at": now + float(body.get("expires_in", 3600)),
        "scope": body.get("scope", (old or {}).get("scope", "")),
    }
    if body.get("open_id") or (old or {}).get("open_id"):  # ID-ul utilizatorului TikTok
        t["open_id"] = body.get("open_id") or old["open_id"]
    return t


def finish(pending, query, now=None):
    """Callback-ul: query = parametrii din URL ({'code': ..., 'state': ...}). → token-uri (dict JSON-serializabil)."""
    now = now if now is not None else time.time()
    if not pending or not hmac.compare_digest(str(query.get("state", "")), pending["state"]):
        raise AuthError("sesiunea de login nu se potrivește; încearcă din nou")
    if now - pending["created"] > PENDING_SEC:
        raise AuthError("login-ul a durat prea mult; încearcă din nou")
    if query.get("error"):  # userul a apăsat Cancel sau a refuzat permisiunile
        raise AuthError(f"conectarea a fost anulată ({query.get('error_description') or query['error']})")
    if not query.get("code"):
        raise AuthError("lipsește codul de autorizare")
    data = {"grant_type": "authorization_code", "code": query["code"], "redirect_uri": pending["redirect_uri"]}
    if "verifier" in pending:
        data["code_verifier"] = pending["verifier"]
    return _tokens(pending["provider"], _token_request(pending["provider"], data), now=now)


def refresh(tokens, now=None):
    if not tokens.get("refresh_token"):
        raise AuthError(f"{_provider(tokens['provider'])['name']}: conectează-te din nou")
    body = _token_request(tokens["provider"], {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]})
    return _tokens(tokens["provider"], body, old=tokens, now=now)


def access_token(tokens, now=None):
    """→ (access_token valid, token-uri poate reîmprospătate). Salvează al doilea dacă s-a schimbat."""
    now = now if now is not None else time.time()
    if tokens["expires_at"] - EARLY_REFRESH > now:
        return tokens["access_token"], tokens
    tokens = refresh(tokens, now)
    return tokens["access_token"], tokens
