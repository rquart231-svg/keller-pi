"""Meldung des Datenchecks durch den Host-Watchdog."""
import importlib.util
import io
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("watchdog", Path(__file__).resolve().parents[2] / "ops/keller-watchdog.py")
wd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wd)


@pytest.fixture
def lauf(monkeypatch):
    st, pushes, erreichbar = {}, [], [True]

    def push(st, key, title, msg):
        if erreichbar[0]:
            pushes.append(msg)
            return True
    monkeypatch.setattr(wd, "push", push)

    def run(*ids, age=7, ha=True):
        erreichbar[0] = ha
        body = json.dumps({"alerts": [{"id": i, "text": i} for i in ids], "age_h": age}).encode()
        monkeypatch.setattr(wd.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(body))
        n = len(pushes)
        wd.check_data(st)
        return pushes[n:]
    return run


def test_gleicher_befund_nur_einmal(lauf):
    assert lauf() == []
    assert len(lauf("a")) == 1
    assert lauf("a") == []
    assert "b" in lauf("a", "b")[0]
    assert lauf() == []
    assert len(lauf("a")) == 1          # war weg und ist wieder da


def test_fehlgeschlagener_push_wird_wiederholt(lauf):
    assert lauf("a", ha=False) == []
    assert len(lauf("a")) == 1


def test_check_laeuft_nicht_mehr(lauf):
    assert "kein Ergebnis" in lauf(age=80)[0]


def test_noch_nie_gelaufen_faellt_nach_zwei_tagen_auf(lauf, monkeypatch):
    assert lauf(age=None) == []         # frisch eingespielt
    monkeypatch.setattr(wd, "now", wd.now + 60 * 3600)
    assert len(lauf(age=None)) == 1


def test_ein_totes_handy_haelt_die_anderen_nicht_auf(monkeypatch):
    def urlopen(req, timeout=None):
        if req.full_url.endswith(("mobile_app_alt", "persistent_notification/create")):
            raise OSError("weg")
        return io.BytesIO(json.dumps([{"domain": "notify", "services": ["mobile_app_alt", "mobile_app_neu"]}]).encode())
    monkeypatch.setattr(wd, "env_value", lambda k: "x")
    monkeypatch.setattr(wd.urllib.request, "urlopen", urlopen)
    assert wd.push({}, "data", "t", "m") is True
