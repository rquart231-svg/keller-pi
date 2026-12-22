"""Bericht fuer den gekapselten Pi-Zugang "kellercode": Datencheck, Pi-Zustand und eingespielter Stand.

Der Zugang sieht weder Dashboard noch Docker noch /home/pi, und das bleibt so. Der Host-Watchdog (root, jede Minute)
legt ihm darum EINE Datei in den Arbeitsspeicher: /run/keller-bericht/bericht.json, root:kellercode, nur lesbar.
Es geht nur in diese eine Richtung, ueber die Datei laesst sich nichts schalten.

Keine Zugangsdaten: Es kommt nur hinein, was unten ausdruecklich aufgezaehlt ist. Freie Texte aus Systemprotokoll und
Fehlermeldungen (koennten Adressen mit Schluesseln enthalten) bleiben draussen, davon nur Quelle, Anzahl und Uhrzeit.
Gibt es die Gruppe kellercode nicht, entsteht kein Bericht.
"""
import grp
import json
import os
import re
import subprocess
import time
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = "/run/keller-bericht"
GROUP = "kellercode"
STATUS = "/run/keller-pi/status.json"
UPDATE_DIR = "/var/lib/keller-auto-update"
DATENCHECK_URL = "http://127.0.0.1/api/datencheck"

NOW_KEYS = ("ts", "model", "cores", "temp", "cpu", "load", "mem", "freq_mhz", "mem_total_gb", "mem_avail_gb", "swap_used_mb",
            "uptime_s", "throttled", "volt", "fan_rpm", "disks", "reboot_required", "kernel")
CONTAINER_KEYS = ("name", "state", "health", "restarts", "started", "cpu", "mem")
# Eingriffe der Selbstheilung: nur diese festen Saetze aus keller-watchdog.py im Wortlaut
EINGRIFFE = re.compile(r"[\w.-]+ unhealthy -> Neustart|Docker antwortet nicht -> docker neu starten"
                       r"|Keine frischen Daten -> Sammler neu starten|Sammler seit 2 h gestoppt -> wieder starten"
                       r"|Seit 60 min keine Daten trotz 3 Sammler-Neustarts -> Pi neu starten"
                       r"|SSD \d+ % voll -> alte Images und Logs aufraeumen")


def _pick(d, keys):
    return {k: d[k] for k in keys if k in d}


def pi_zustand():
    with open(STATUS) as f:
        d = json.load(f)
    return {
        "jetzt": _pick(d["now"], NOW_KEYS),
        "tage": {day: {k: {"min": s["min"], "max": s["max"], "mittel": round(s["sum"] / s["n"], 1)} for k, s in v.items()}
                 for day, v in d.get("days", {}).items()},
        "container": [_pick(c, CONTAINER_KEYS) for c in d.get("containers", [])],
        "fehler_24h": [_pick(e, ("source", "count", "last")) for e in d.get("errors", [])],
        "eingriffe_7_tage": [{"ts": a["ts"], "text": a["msg"] if EINGRIFFE.fullmatch(a["msg"]) else "(Text weggelassen)"}
                             for a in d.get("watchdog", [])],
    }


def datencheck():
    with urllib.request.urlopen(DATENCHECK_URL, timeout=8) as r:
        return _pick(json.loads(r.read()), ("last", "alerts", "age_h", "history"))


def _git(*args):
    # Das Repo gehoert pi, der Watchdog laeuft als root: ohne safe.directory verweigert git
    return subprocess.run(["git", "-c", f"safe.directory={REPO}", "-C", REPO, *args], capture_output=True, text=True,
                          timeout=10, check=True).stdout.strip()


def _commit(ref):
    h, ts, subject = _git("log", "-1", "--format=%H%n%ct%n%s", ref).split("\n", 2)
    return {"commit": h, "ts": int(ts), "titel": subject}


def _merker(name):
    """Merkdatei von scripts/auto-update.sh: nur Commit-Kennungen durchlassen. None = Datei gibt es nicht."""
    try:
        with open(os.path.join(UPDATE_DIR, name)) as f:
            return re.findall(r"\b[0-9a-f]{40}\b", f.read())
    except FileNotFoundError:
        return None


def stand():
    return {"eingespielt": _commit("HEAD"), "main_zuletzt_geholt": _commit("refs/remotes/origin/main"),
            "fehlgeschlagen": _merker("failed"), "blockiert": _merker("blocked"), "laeuft_gerade": _merker("laufend")}


def erstellen(now):
    d = {"erstellt": int(now), "erstellt_text": time.strftime("%d.%m.%Y %H:%M:%S %Z", time.localtime(now))}
    for name, fn in (("stand", stand), ("datencheck", datencheck), ("pi", pi_zustand)):
        try:
            d[name] = fn()
        except Exception as e:      # ein fehlender Teil steht sichtbar im Bericht, nur die Art des Fehlers, nie sein Text
            d[name] = {"nicht_verfuegbar": type(e).__name__}
    return d


def schreiben(now=None):
    try:
        gid = grp.getgrnam(GROUP).gr_gid
    except KeyError:
        return False
    d = erstellen(now or time.time())
    os.makedirs(OUT_DIR, exist_ok=True)
    os.chown(OUT_DIR, 0, gid)
    os.chmod(OUT_DIR, 0o750)
    path = os.path.join(OUT_DIR, "bericht.json")
    with open(path + ".tmp", "w") as f:
        os.fchown(f.fileno(), 0, gid)
        os.fchmod(f.fileno(), 0o640)
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)
    return True
