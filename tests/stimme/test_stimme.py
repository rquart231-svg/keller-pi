"""Dienst „stimme“: Eingaben prüfen, Fehler sauber melden, Mundbewegung. Das Sprachmodell selbst wird hier nicht geladen."""
import hashlib
import io
import json
import sys
import tarfile
import threading
import types
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "stimme"))
import laden  # noqa: E402
import main  # noqa: E402


@pytest.mark.parametrize("d", [[], {}, {"saetze": []}, {"saetze": "x"}, {"saetze": [{"text": " "}]}, {"saetze": [{}]},
                               {"saetze": [{"text": "a"}] * 81}, {"saetze": [{"text": "a" * 6001}]}])
def test_falsche_eingaben(d):
    with pytest.raises((ValueError, KeyError)):
        main.pruefe(json.dumps(d))


def test_pause_begrenzt():
    r = main.pruefe('{"saetze": [{"text": " Hallo ", "pause": 99}, {"text": "Du"}]}')
    assert r["saetze"] == [{"text": "Hallo", "pause": 3.0}, {"text": "Du", "pause": 0.3}]


def test_http(monkeypatch):
    monkeypatch.setattr(laden, "da", lambda: True)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), main.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"

    def post(body):
        try:
            with urllib.request.urlopen(urllib.request.Request(url + "/sprich", data=body), timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    gut = b'{"saetze": [{"text": "Hallo"}]}'
    assert urllib.request.urlopen(url + "/health", timeout=10).status == 200
    monkeypatch.setattr(main, "sprich", lambda a: b'{"dauer": 1}')
    assert post(gut) == (200, b'{"dauer": 1}') and post(b"quatsch")[0] == 400

    def kaputt(a):
        raise RuntimeError("Modell fehlt")
    monkeypatch.setattr(main, "sprich", kaputt)
    assert post(gut)[0] == 500 and post(gut)[0] == 500           # Sperre wird nach einem Fehler wieder frei
    with main._lock:
        assert post(gut)[0] == 503
    monkeypatch.setattr(laden, "da", lambda: False)
    assert post(gut)[0] == 503 and urllib.request.urlopen(url + "/health", timeout=10).status == 200     # ohne Modell gesund
    srv.shutdown()


def test_modell_laden_mit_wiederholung(tmp_path, monkeypatch):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:bz2") as t:
        for n in ("x/s.onnx", "x/s.onnx.json", "x/MODEL_CARD", "x/espeak/zuviel"):
            i = tarfile.TarInfo(n)
            i.size = 3
            t.addfile(i, io.BytesIO(b"abc"))
    antworten = [OSError("Netz weg"), b"kaputt", b.getvalue()]

    def urlopen(url, timeout):
        a = antworten.pop(0)
        if isinstance(a, Exception):
            raise a
        return io.BytesIO(a)
    monkeypatch.setattr(laden.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(laden, "MODELL", str(tmp_path / "s.onnx"))
    monkeypatch.setattr(laden, "SHA256", hashlib.sha256(b.getvalue()).hexdigest())
    pausen = []
    monkeypatch.setattr(laden.time, "sleep", pausen.append)
    laden.sicherstellen()
    assert laden.da() and pausen == [60, 120] and sorted(p.name for p in tmp_path.iterdir()) == ["MODEL_CARD", "s.onnx", "s.onnx.json"]


def test_mund_folgt_der_lautstaerke(monkeypatch):
    np = pytest.importorskip("numpy")
    for n in ("lameenc", "piper_tts"):
        monkeypatch.setitem(sys.modules, n, types.SimpleNamespace(PiperVoice=None))
    import sprich
    t = np.arange(22050) / 22050
    ton = (np.sin(2 * np.pi * 300 * t) * 12000 * (t < .5)).astype(np.int16)
    m = sprich.mund(ton, 22050)
    assert len(m) == 50 and m.isdigit()
    assert int(m[10]) >= 8 and int(m[40]) == 0                   # laut: offen, still: zu
    assert sprich.mund(np.zeros(5000, np.int16), 22050) and sprich.mund(np.zeros(0, np.int16), 22050) == ""


def test_dienst_ist_abgeschottet():
    d = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["stimme"]
    assert "ports" not in d and "env_file" not in d and "devices" not in d
    assert d["volumes"] == ["stimme-modell:/modell"]
    assert d["read_only"] and d["mem_limit"] and d["cap_drop"] == ["ALL"]
