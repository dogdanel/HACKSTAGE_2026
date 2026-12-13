"""Sign in with Google (YouTube), shared by server.py (Fan Pulse) and amprenta/monitor.py.

The OAuth client comes from the GOOGLE_OAUTH_CLIENT environment variable (the JSON Google gives for a "Web
application" client; used on Railway) or from client_secret.json next to this file (a "Desktop app" client, laptop
only). YouTube Data API v3 must be enabled in the Cloud project, and every account that signs in added as a Test
user while the consent screen is in Testing mode.
"""
import json
import os
import secrets
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import quote

SECRET = Path(__file__).with_name("client_secret.json")
SCOPES = ["https://www.googleapis.com/auth/youtube.readonly"]
# Google may hand back scopes the account granted this app earlier (e.g. yt-analytics); accept them instead of failing
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
# shortcut: logins live in memory and are lost on restart; move to a database before deploying for real
SESSIONS = {}  # session id -> google credentials
PENDING = {}  # oauth state -> Flow (keeps the PKCE verifier between /login and the callback)


def cookie_name(port):
    # cookies ignore the port, so each app on localhost needs its own name or they log each other out
    return f"sid_{port}"


def session_id(headers, port):
    c = SimpleCookie(headers.get("Cookie", ""))
    name = cookie_name(port)
    return c[name].value if name in c else None


def client_config():
    """The OAuth client: GOOGLE_OAUTH_CLIENT (server) or client_secret.json (laptop). None when neither exists."""
    env = os.environ.get("GOOGLE_OAUTH_CLIENT", "").strip()
    if env:
        return json.loads(env)
    return json.loads(SECRET.read_text(encoding="utf-8")) if SECRET.exists() else None


def login_url(host, port, scheme="http"):
    """Google sign-in URL. Raises ValueError with a message for the user."""
    cfg = client_config()
    if not cfg:
        raise ValueError(f"Lipsește clientul Google: variabila GOOGLE_OAUTH_CLIENT sau {SECRET.name} în {SECRET.parent}")
    redirect = f"{scheme}://{host}/oauth2callback"
    if "web" in cfg:   # Web application: only the addresses registered in Google Cloud Console
        if redirect not in cfg["web"].get("redirect_uris", []):
            raise ValueError(f"Adresa {redirect} nu e înregistrată la clientul Google (Authorized redirect URIs)")
    elif host not in (f"localhost:{port}", f"127.0.0.1:{port}"):  # Desktop app: loopback redirects only
        raise ValueError(f"Deschide pagina pe http://localhost:{port}")
    from google_auth_oauthlib.flow import Flow
    flow = Flow.from_client_config(cfg, SCOPES, redirect_uri=redirect)
    # consent: Google trimite refresh token doar la acord; fara el, un cont care a mai acceptat nu primeste unul
    url, state = flow.authorization_url(prompt="consent select_account")
    PENDING[state] = flow
    return url


def finish_login(q, port, secure=False):
    """Handles /oauth2callback. Returns (redirect location, Set-Cookie value or None)."""
    flow = PENDING.pop(q.get("state", ""), None)
    if not flow or "code" not in q:  # unknown state (forged/replayed) or the user pressed Cancel
        return "/", None
    try:
        flow.fetch_token(code=q["code"])
    except Exception as e:
        return "/?error=" + quote(f"Login eșuat: {e}"), None
    sid = secrets.token_urlsafe(32)
    SESSIONS[sid] = flow.credentials
    return "/", f"{cookie_name(port)}={sid}; Path=/; HttpOnly; SameSite=Lax" + ("; Secure" if secure else "")


def logout(headers, port):
    SESSIONS.pop(session_id(headers, port), None)
    return f"{cookie_name(port)}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"


def me(headers, port):
    """(http status, body) for /api/me: channel name, avatar and the latest 3 videos."""
    sid = session_id(headers, port)
    creds = SESSIONS.get(sid)
    if not creds:
        return 401, {"logged_in": False}
    from google.auth.exceptions import RefreshError
    try:
        return 200, {"logged_in": True, **latest_videos(creds)}
    except RefreshError as e:  # login expired or revoked: sign in again
        SESSIONS.pop(sid, None)
        return 401, {"logged_in": False, "error": str(e)}
    except Exception as e:  # e.g. API disabled in the Cloud project: stay signed in, show the reason
        return 502, {"logged_in": False, "error": str(e)}


def latest_videos(creds, n=3):
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=creds)
    channels = yt.channels().list(part="snippet,contentDetails", mine=True).execute().get("items", [])
    if not channels:
        return {"channel": None, "avatar": None, "videos": []}
    ch = channels[0]
    items = yt.playlistItems().list(part="snippet", maxResults=n,
                                    playlistId=ch["contentDetails"]["relatedPlaylists"]["uploads"]).execute()
    videos = []
    for it in items.get("items", []):
        s = it["snippet"]
        vid = s["resourceId"]["videoId"]
        videos.append({"id": vid, "title": s["title"], "published": s["publishedAt"][:10],
                       "thumbnail": s.get("thumbnails", {}).get("medium", {}).get("url"),
                       "url": f"https://www.youtube.com/watch?v={vid}"})
    return {"channel": ch["snippet"]["title"], "videos": videos,
            "avatar": ch["snippet"].get("thumbnails", {}).get("default", {}).get("url")}
