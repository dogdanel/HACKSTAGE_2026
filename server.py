"""Local web UI for fanpulse.py, with "Sign in with Google" so each artist sees their own latest videos.

Run: python server.py  then open http://localhost:8000   (Google setup: see google_login.py)
"""
import json
import re
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import google_login
from fanpulse import analyze

ROOT = Path(__file__).parent
PORT = 8000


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

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path in ("/", "/index.html"):  # only the page itself, not the rest of the repo
            return super().do_GET()
        if u.path == "/api":
            return self.fan_pulse(q.get("url", ""))
        if u.path == "/login":
            try:
                return self.redirect(google_login.login_url(self.headers.get("Host", ""), PORT))
            except ValueError as e:  # message has diacritics: show it on the page, not in the HTTP status line
                return self.redirect("/?error=" + quote(str(e)))
        if u.path == "/oauth2callback":
            return self.redirect(*google_login.finish_login(q, PORT))
        if u.path == "/logout":
            return self.redirect("/", google_login.logout(self.headers, PORT))
        if u.path == "/api/me":
            return self.send_json(*google_login.me(self.headers, PORT))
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


if __name__ == "__main__":
    print(f"http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
