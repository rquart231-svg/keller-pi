"""Bericht für den gekapselten Pi-Zugang: vollständig, nur lesbar, ohne Zugangsdaten."""
import importlib.util
import io
import json
import os
import re
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

OPS = Path(__file__).resolve().parents[2] / "ops"
spec = importlib.util.spec_from_file_location("bericht", OPS / "bericht.py")
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)

GEHEIM = "token=GEHEIM123"
STATUS = {
    "_cpu": [1, 2], "_slow": 90, "now": {"ts": 100, "temp": 48.5, "neu": GEHEIM},
    "days": {"2026-12-22": {"temp": {"min": 40, "min_ts": 1, "max": 50, "max_ts": 2, "sum": 90.0, "n": 2}}},
    "containers": [{"name": "web", "state": "running", "health": "healthy", "restarts": 0, "env": GEHEIM}],
    "errors": [{"source": "curl", "count": 3, "last": 99, "msg": "https://x/?" + GEHEIM}],
    "watchdog": [{"ts": 1, "msg": "keller-pi-web-1 unhealthy -> Neustart"},
                 {"ts": 2, "msg": "Push fehlgeschlagen: " + GEHEIM},
                 {"ts": 3, "msg": "keller-pi-web-1 unhealthy -> Neustart " + GEHEIM}],
}
CHECK = {"last": {"day": "2026-12-21", "count": 40, "findings": []}, "alerts": [], "age_h": 9.6, "history": [], "neu": GEHEIM}


@pytest.fixture
def pi(tmp_path, monkeypatch):
    repo, upd = tmp_path / "repo", tmp_path / "upd"
    upd.mkdir()

    def git(*a):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                              check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    git("commit", "-q", "--allow-empty", "-m", "Alter Stand")
    alt = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", "Neuer Stand")
    neu = git("rev-parse", "HEAD")
    git("update-ref", "refs/remotes/origin/main", neu)
    git("reset", "-q", "--hard", alt)
    (repo / ".git/FETCH_HEAD").write_text(neu)
    os.utime(repo / ".git/FETCH_HEAD", (900, 900))
    (tmp_path / "status.json").write_text(json.dumps(STATUS))
    chowns = []
    monkeypatch.setattr(b, "REPO", str(repo))
    monkeypatch.setattr(b, "UPDATE_DIR", str(upd))
    monkeypatch.setattr(b, "STATUS", str(tmp_path / "status.json"))
    monkeypatch.setattr(b, "OUT_DIR", str(tmp_path / "aus"))
    monkeypatch.setattr(b.grp, "getgrnam", lambda n: SimpleNamespace(gr_gid=4711))
    monkeypatch.setattr(b.os, "chown", lambda p, u, g: chowns.append((u, g)))
    monkeypatch.setattr(b.os, "fchown", lambda p, u, g: chowns.append((u, g)))
    monkeypatch.setattr(b.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(CHECK).encode()))

    def lesen():
        assert b.schreiben(1000)
        return json.loads((tmp_path / "aus/bericht.json").read_text())
    return SimpleNamespace(lesen=lesen, alt=alt, neu=neu, upd=upd, tmp=tmp_path, chowns=chowns)


def test_inhalt(pi):
    d = pi.lesen()
    assert d["erstellt"] == 1000
    assert d["stand"]["eingespielt"]["commit"] == pi.alt and d["stand"]["eingespielt"]["titel"] == "Alter Stand"
    assert d["stand"]["github_main"]["commit"] == pi.neu and d["stand"]["github_abruf_ts"] == 900
    assert d["stand"]["fehlgeschlagen"] is None
    assert d["datencheck"]["last"]["count"] == 40 and d["datencheck"]["age_h"] == 9.6
    assert d["pi"]["jetzt"] == {"ts": 100, "temp": 48.5}
    assert d["pi"]["tage"]["2026-12-22"]["temp"] == {"min": 40, "max": 50, "mittel": 45.0}
    assert d["pi"]["stand_container_fehler_eingriffe"] == 90
    assert d["pi"]["container"] == [{"name": "web", "state": "running", "health": "healthy", "restarts": 0}]
    assert d["pi"]["fehler_24h"] == [{"source": "curl", "count": 3, "last": 99}]
    assert d["pi"]["eingriffe_7_tage"][0]["text"] == "keller-pi-web-1 unhealthy -> Neustart"


def test_keine_freien_texte(pi):
    (pi.upd / "failed").write_text(f"{pi.neu}\n{GEHEIM}\n")
    d = pi.lesen()
    assert "GEHEIM" not in json.dumps(d)
    assert d["stand"]["fehlgeschlagen"] == [pi.neu]


def test_rechte(pi):
    pi.lesen()
    mode = lambda p: stat.S_IMODE(os.stat(p).st_mode)
    assert mode(pi.tmp / "aus") == 0o750 and mode(pi.tmp / "aus/bericht.json") == 0o640
    assert set(pi.chowns) == {(0, 4711)}        # root:kellercode, der Zugang selbst darf nichts schreiben


def test_fehlende_teile_stehen_sichtbar_drin(pi, monkeypatch):
    def weg(*a, **k):
        raise OSError(GEHEIM)
    monkeypatch.setattr(b.urllib.request, "urlopen", weg)
    (pi.tmp / "status.json").write_text("{kaputt")
    d = pi.lesen()
    assert d["datencheck"] == {"nicht_verfuegbar": "OSError"} and "nicht_verfuegbar" in d["pi"]
    assert d["stand"]["eingespielt"]["commit"] == pi.alt


def test_unvollstaendiger_zustand_sieht_nicht_wie_alles_gut_aus(pi):
    (pi.tmp / "status.json").write_text(json.dumps({"now": {"ts": 100}, "containers": []}))
    d = pi.lesen()["pi"]
    assert all("nicht_verfuegbar" in d[k] for k in ("container", "fehler_24h", "eingriffe_7_tage"))


def test_ohne_einspiel_ordner_kein_scheinbar_guter_stand(pi):
    pi.upd.rmdir()
    assert "nicht_verfuegbar" in pi.lesen()["stand"]


def test_gescheiterter_abruf_von_github(pi):
    repo = pi.tmp / "repo"
    subprocess.run(["git", "-C", str(repo), "fetch", "-q", str(pi.tmp / "gibtsnicht")], capture_output=True)
    assert pi.lesen()["stand"]["github_abruf_ts"] in (None, 900)      # nie als frischer Abruf


def test_ohne_gruppe_kein_bericht(pi, monkeypatch):
    def fehlt(n):
        raise KeyError(n)
    monkeypatch.setattr(b.grp, "getgrnam", fehlt)
    assert b.schreiben(1000) is False
    assert not (pi.tmp / "aus").exists()


def test_alle_eingriffstexte_des_watchdogs_sind_bekannt():
    """Neuer oder geänderter Eingriff im Watchdog: sonst stünde im Bericht nur "(Text weggelassen)"."""
    saetze = re.findall(r'log\(f?"([^"]*->[^"]*)"\)', (OPS / "keller-watchdog.py").read_text())
    assert len(saetze) >= 8
    werte = {"{name}": "keller-pi-web-1", "{act}": "['web', 'go2rtc']", "{pin}": "17", "{pct:.0f}": "86"}
    for s in saetze:
        for k, v in werte.items():
            s = s.replace(k, v)
        assert b.EINGRIFFE.fullmatch(s), s


@pytest.mark.parametrize("absturz", [False, True])
def test_watchdog_schreibt_bericht_zuletzt(tmp_path, absturz):
    """Auch in der Wartungspause und wenn der Watchdog selbst abstürzt."""
    ops = tmp_path / "ops"
    ops.mkdir()
    (ops / "keller-watchdog.py").write_text((OPS / "keller-watchdog.py").read_text())
    (ops / "pi-status.py").write_text("def collect(now): pass")
    (ops / "bericht.py").write_text("def schreiben(): print('BERICHT')")
    state = tmp_path / "state"
    if absturz:
        state.write_text("")            # Datei statt Ordner: main() bricht ab
    else:
        state.mkdir()
        (state / "pause").touch()
    p = subprocess.run(["python3", str(ops / "keller-watchdog.py")], capture_output=True, text=True,
                       env={**os.environ, "WATCHDOG_STATE": str(state), "WATCHDOG_REPO": str(tmp_path), "WATCHDOG_DRY": "1"})
    assert p.stdout.strip().endswith("BERICHT") and p.returncode == (1 if absturz else 0)


def test_fehler_im_bericht_stoert_den_watchdog_nicht(tmp_path, monkeypatch):
    s = importlib.util.spec_from_file_location("watchdog", OPS / "keller-watchdog.py")
    wd = importlib.util.module_from_spec(s)
    s.loader.exec_module(wd)
    (tmp_path / "ops").mkdir()
    (tmp_path / "ops/bericht.py").write_text("raise RuntimeError('x')")
    monkeypatch.setattr(wd, "REPO", str(tmp_path))
    wd.bericht()
