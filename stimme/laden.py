"""Beim Bauen: Stimme „Thorsten“ (hohe Qualität, Lizenz CC0) laden, Prüfsumme vergleichen, die nötigen Dateien nach /modell."""
import hashlib
import io
import os
import tarfile
import urllib.request

URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-de_DE-thorsten-high.tar.bz2"
SHA256 = "dd4ed1b0d42c30a1a4862fc2b243e8044d52b8889c9ff3d1e99e92028888bc4a"

if __name__ == "__main__":
    roh = urllib.request.urlopen(URL, timeout=300).read()
    if hashlib.sha256(roh).hexdigest() != SHA256:
        raise SystemExit("Prüfsumme der Stimme stimmt nicht")
    os.makedirs("/modell", exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(roh)) as t:
        for m in t.getmembers():
            if m.isfile() and m.name.endswith((".onnx", ".onnx.json", "MODEL_CARD")):
                with open("/modell/" + os.path.basename(m.name), "wb") as f:
                    f.write(t.extractfile(m).read())
