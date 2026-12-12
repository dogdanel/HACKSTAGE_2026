"""Local web UI for fanpulse.py, with "Sign in with Google" so each artist sees their own latest videos.

Run: python server.py  then open http://localhost:8000
Needs client_secret.json (Google OAuth client) next to this file, and every account that signs in must be a
Test user on the OAuth consent screen while the app is in Testing mode.
"""
import json
import os
import re
import secrets
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from fanpulse import analyze

ROOT = Path(__file__).parent
SECRET = ROOT / "client_secret.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.readonly"]
# Google may hand back scopes the account granted this app earlier (e.g. yt-analytics); accept them instead of failing
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
HOSTS = {"localhost:8000", "127.0.0.1:8000"}  # loopback redirects are allowed for a Desktop OAuth client
# shortcut: logins live in memory and are lost on restart; move to a database before deploying for real
SESSIONS = {}  # session id -> google credentials
PENDING = {}  # oauth state -> Flow (keeps the PKCE verifier between /login and the callback)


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


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def send_json(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, to, cookie=None):
        self.send_response(302)
        self.send_header("Location", to)
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()

    def session_id(self):
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return c["sid"].value if "sid" in c else None

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path in ("/", "/index.html"):  # only the page itself, not the rest of the repo
            return super().do_GET()
        if u.path == "/api":
            return self.fan_pulse(q.get("url", ""))
        if u.path == "/login":
            return self.login()
        if u.path == "/oauth2callback":
            return self.callback(q)
        if u.path == "/logout":
            SESSIONS.pop(self.session_id(), None)
            return self.redirect("/", "sid=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax")
        if u.path == "/api/me":
            return self.me()
        self.send_error(404)

    def fan_pulse(self, text):
        # accept pasted text around the link, e.g. a whole command line
        m = re.search(r'https?://[^\s"\']+', text)
        try:
            if not m:
                raise ValueError("Pune un link valid (http/https).")
            self.send_json(200, analyze(m.group()))
        except Exception as e:  # yt-dlp errors: unsupported site, private video, comments off...
            self.send_json(400, {"error": str(e)})

    def login(self):
        host = self.headers.get("Host", "")
        if host not in HOSTS:
            return self.send_error(400, "Deschide pagina pe http://localhost:8000")
        if not SECRET.exists():
            return self.send_error(500, "Lipsește client_secret.json lângă server.py")
        from google_auth_oauthlib.flow import Flow
        flow = Flow.from_client_secrets_file(str(SECRET), SCOPES, redirect_uri=f"http://{host}/oauth2callback")
        url, state = flow.authorization_url(prompt="select_account")
        PENDING[state] = flow
        self.redirect(url)

    def callback(self, q):
        flow = PENDING.pop(q.get("state", ""), None)
        if not flow or "code" not in q:  # unknown state (forged/replayed) or the user pressed Cancel
            return self.redirect("/")
        try:
            flow.fetch_token(code=q["code"])
        except Exception as e:
            return self.redirect("/?error=" + quote(f"Login eșuat: {e}"))
        sid = secrets.token_urlsafe(32)
        SESSIONS[sid] = flow.credentials
        self.redirect("/", f"sid={sid}; Path=/; HttpOnly; SameSite=Lax")

    def me(self):
        creds = SESSIONS.get(self.session_id())
        if not creds:
            return self.send_json(401, {"logged_in": False})
        from google.auth.exceptions import RefreshError
        try:
            self.send_json(200, {"logged_in": True, **latest_videos(creds)})
        except RefreshError as e:  # login expired or revoked: sign in again
            SESSIONS.pop(self.session_id(), None)
            self.send_json(401, {"logged_in": False, "error": str(e)})
        except Exception as e:  # e.g. API disabled in the Cloud project: stay signed in, show the reason
            self.send_json(502, {"logged_in": False, "error": str(e)})


if __name__ == "__main__":
    print("http://localhost:8000")
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
