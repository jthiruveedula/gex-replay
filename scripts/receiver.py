"""Localhost receiver: browser page POSTs captured API responses here; saved to data/raw/."""
import hashlib, json, re
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

class H(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self):
        self.send_response(204); self._cors(); self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        url, text = body["url"], body["text"]
        name = re.sub(r"[^A-Za-z0-9=&._-]+", "_", (lambda u: u.path.lstrip("/") + ("?" + u.query if u.query else ""))(urlsplit(url)))[:150]
        name += "_" + hashlib.md5(url.encode()).hexdigest()[:6] + ".json"
        (RAW / name).write_text(text)
        self.send_response(200); self._cors(); self.end_headers(); self.wfile.write(name.encode())

    def log_message(self, *a): pass

HTTPServer(("127.0.0.1", 8765), H).serve_forever()
