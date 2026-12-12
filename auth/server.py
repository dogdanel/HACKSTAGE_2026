"""Pagină demo: artistul își conectează TikTok, Spotify și YouTube Music. Uz: python server.py → http://127.0.0.1:8050

BASE_URL (implicit http://127.0.0.1:8050) = adresa publică a serverului; redirect URI-ul înregistrat la fiecare
platformă e BASE_URL/callback/<platformă>. TikTok cere https, deci local merge doar printr-un tunel (vezi README).
"""
import html
import os
import secrets
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from oauth import PROVIDERS, AuthError, finish, start

PORT = 8050
BASE_URL = os.environ.get("BASE_URL", f"http://127.0.0.1:{PORT}").rstrip("/")
# shortcut: sesiunile și token-urile stau în memorie și se pierd la restart; în site se salvează per artist
SESSIONS = {}  # sid -> {"pending": {provider: pending}, "tokens": {provider: tokens}}

PAGE = """<!doctype html><html lang="ro"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Conturi conectate</title>
<style>body{{font:16px system-ui;max-width:520px;margin:40px auto;padding:0 16px}}li{{display:flex;justify-content:space-between;
align-items:center;padding:14px 0;border-bottom:1px solid #ddd}}ul{{list-style:none;padding:0}}a.btn{{padding:8px 14px;border-radius:6px;
background:#111;color:#fff;text-decoration:none}}a.quiet{{background:#eee;color:#111}}.err{{color:#b00020}}small{{color:#555}}</style>
<h1>Conturi conectate</h1>{error}<ul>{rows}</ul></html>"""


class Handler(BaseHTTPRequestHandler):
    def session(self):
        c = SimpleCookie(self.headers.get("Cookie", ""))
        sid = c["sid"].value if "sid" in c and c["sid"].value in SESSIONS else None
        if not sid:
            sid = secrets.token_urlsafe(32)
            SESSIONS[sid] = {"pending": {}, "tokens": {}}
        return sid, SESSIONS[sid]

    def reply(self, code, body=b"", location=None, sid=None):
        self.send_response(code)
        if location:
            self.send_header("Location", location)
        if sid:
            self.send_header("Set-Cookie", f"sid={sid}; Path=/; HttpOnly; SameSite=Lax")
        if body:
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        sid, s = self.session()
        parts = u.path.strip("/").split("/")
        try:
            if parts[0] == "login" and len(parts) == 2:
                url, s["pending"][parts[1]] = start(parts[1], f"{BASE_URL}/callback/{parts[1]}")
                return self.reply(302, location=url, sid=sid)
            if parts[0] == "callback" and len(parts) == 2:
                s["tokens"][parts[1]] = finish(s["pending"].pop(parts[1], None), q)
                return self.reply(302, location="/", sid=sid)
            if parts[0] == "logout" and len(parts) == 2:
                s["tokens"].pop(parts[1], None)
                return self.reply(302, location="/", sid=sid)
        except AuthError as e:
            return self.reply(302, location="/?error=" + quote(str(e)), sid=sid)
        if u.path != "/":
            return self.reply(404, b"404")
        rows = "".join(
            f"<li><span>{html.escape(p['name'])}<br><small>{'conectat' if k in s['tokens'] else 'neconectat'}</small></span>"
            + (f'<a class="btn quiet" href="/logout/{k}">Deconectează</a>' if k in s["tokens"]
               else f'<a class="btn" href="/login/{k}">Conectează</a>') + "</li>"
            for k, p in PROVIDERS.items())
        error = f'<p class="err" role="alert">{html.escape(q["error"])}</p>' if q.get("error") else ""
        self.reply(200, PAGE.format(rows=rows, error=error).encode(), sid=sid)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"{BASE_URL}  (redirect URI-uri: {BASE_URL}/callback/spotify | tiktok | youtube_music)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
