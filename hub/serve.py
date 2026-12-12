"""Serveste pagina hub local: python hub/serve.py  ->  http://127.0.0.1:8050
(http.server simplu, dar cu tipul corect pentru .apk; fara el Android salveaza APK-ul ca fisier necunoscut)."""
import functools, os, sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

SimpleHTTPRequestHandler.extensions_map[".apk"] = "application/vnd.android.package-archive"
host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"   # 0.0.0.0 ca sa o deschida si telefonul din Wi-Fi
handler = functools.partial(SimpleHTTPRequestHandler, directory=os.path.dirname(os.path.abspath(__file__)))
print(f"Hub: http://{host}:8050")
ThreadingHTTPServer((host, 8050), handler).serve_forever()
