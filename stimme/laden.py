"""Stimme „Thorsten“ (hohe Qualität, Lizenz CC0) einmalig laden: Prüfsumme vergleichen, die nötigen Dateien in den Ordner legen.
Geschieht im laufenden Dienst statt beim Bauen, damit ein Netzfehler nie das automatische Einspielen scheitern lässt."""
import hashlib
import io
import os
import tarfile
import time
import urllib.request

URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-de_DE-thorsten-high.tar.bz2"
SHA256 = "dd4ed1b0d42c30a1a4862fc2b243e8044d52b8889c9ff3d1e99e92028888bc4a"
MODELL = os.environ.get("STIMME_MODELL", "/modell/de_DE-thorsten-high.onnx")


def da():
    return os.path.exists(MODELL) and os.path.exists(MODELL + ".json")


def laden():
    with urllib.request.urlopen(URL, timeout=120) as r:
        roh = r.read()
    if hashlib.sha256(roh).hexdigest() != SHA256:
        raise ValueError("Prüfsumme der Stimme stimmt nicht")
    ordner = os.path.dirname(MODELL)
    with tarfile.open(fileobj=io.BytesIO(roh)) as t:
        # Das Modell zuletzt und erst fertig umbenennen: da() ist nie wahr, solange etwas fehlt
        for m in sorted((m for m in t.getmembers() if m.isfile() and m.name.endswith((".onnx", ".onnx.json", "MODEL_CARD"))),
                        key=lambda m: m.name.endswith(".onnx")):
            ziel = os.path.join(ordner, os.path.basename(m.name))
            with open(ziel + ".tmp", "wb") as f:
                f.write(t.extractfile(m).read())
                f.flush()
                os.fsync(f.fileno())  # sonst bliebe nach einem Stromausfall womöglich eine leere Datei unter dem fertigen Namen
            os.replace(ziel + ".tmp", ziel)


def sicherstellen(pause=60):
    """Bis es klappt versuchen, mit wachsender Pause (höchstens 1 h)."""
    while not da():
        try:
            laden()
            print("stimme: Modell geladen", flush=True)
        except Exception as e:
            print("stimme: Modell laden:", e, flush=True)
            time.sleep(pause)
            pause = min(3600, pause * 2)
