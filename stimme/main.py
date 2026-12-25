"""Dienst „stimme“: macht aus Sätzen gesprochenes Deutsch (Piper, Stimme „Thorsten“, CC0). Läuft ganz auf dem Pi;
nur beim allerersten Start wird die Stimme geladen.

POST /sprich  {"saetze": [{"text": "...", "pause": 0.3}, ...]}  ->  siehe sprich.py
GET  /health
Nur im Docker-Netz erreichbar (kein Port nach außen). Immer nur ein Auftrag gleichzeitig, mit niedriger Priorität, damit
Sammler und Dashboard Vorrang haben."""
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import laden

MAX_SAETZE, MAX_ZEICHEN, MAX_BYTES, TIMEOUT = 80, 6000, 100_000, 900
SPRICH = str(Path(__file__).with_name("sprich.py"))
_lock = threading.Lock()


def pruefe(roh):
    """Eingabe prüfen -> bereinigter Auftrag oder ValueError."""
    d = json.loads(roh)
    s = d.get("saetze") if isinstance(d, dict) else None
    if not isinstance(s, list) or not 0 < len(s) <= MAX_SAETZE:
        raise ValueError("saetze fehlt oder zu viele")
    out = []
    for x in s:
        text = str(x["text"]).strip()
        if not text:
            raise ValueError("leerer Satz")
        out.append({"text": text, "pause": min(3.0, max(0.0, float(x.get("pause", 0.3))))})
    if sum(len(x["text"]) for x in out) > MAX_ZEICHEN:
        raise ValueError("Text zu lang")
    return {"saetze": out}


def sprich(auftrag):
    r = subprocess.run(["nice", "-n", "15", sys.executable, "-W", "ignore", SPRICH], input=json.dumps(auftrag).encode(),
                       capture_output=True, timeout=TIMEOUT)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors="replace")[-400:])
    return r.stdout


class Handler(BaseHTTPRequestHandler):
    def antwort(self, code, body, typ="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.antwort(200 if self.path == "/health" else 404, b"{}")

    def do_POST(self):
        if self.path != "/sprich":
            return self.antwort(404, b"{}")
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BYTES:
            return self.antwort(413, b"{}")
        try:
            auftrag = pruefe(self.rfile.read(n))
        except (ValueError, KeyError, TypeError) as e:
            return self.antwort(400, json.dumps({"fehler": str(e)}).encode())
        if not laden.da():
            return self.antwort(503, b'{"fehler": "Stimme wird noch geladen"}')
        if not _lock.acquire(blocking=False):
            return self.antwort(503, b'{"fehler": "spricht gerade"}')
        try:
            self.antwort(200, sprich(auftrag))
        except Exception as e:
            print("stimme:", e, flush=True)
            self.antwort(500, b'{"fehler": "Sprachausgabe fehlgeschlagen"}')
        finally:
            _lock.release()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    threading.Thread(target=laden.sicherstellen, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
