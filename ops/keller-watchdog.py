#!/usr/bin/env python3
"""Host-Watchdog fuer den Keller-Pi: heilt, statt nur zu warnen.

Laeuft jede Minute als systemd-Timer (ops/keller-watchdog.timer) als root, nur Python-Standardbibliothek.
Prueft der Reihe nach und greift selbst ein:

  1. Docker antwortet nicht                     -> docker neu starten
  2. Container "unhealthy" (Healthcheck)        -> Container neu starten (je Container hoechstens alle 10 min)
  3. Dienst aus docker-compose.yml laeuft nicht -> docker compose up -d --no-build --no-recreate
  4. Keine frischen Deye-Werte in VictoriaMetrics:
       ab  5 min -> Sammler neu starten (hoechstens alle 15 min)
       ab 30 min -> Push aufs Handy (hoechstens alle 2 h)
       ab 60 min und Sammler schon 3x neu gestartet -> Pi neu starten (hoechstens alle 12 h,
                    heilt z. B. einen haengenden USB-RS485-Adapter)
  5. SSD fast voll                              -> alte Images/Logs aufraeumen, ab 90 % Push
  6. Datenquelle faellt aus / Datencheck findet falsche Werte -> Push

Wartung: Datei /var/lib/keller-watchdog/pause anlegen (sudo touch ...) -> Watchdog greift nicht ein.
Protokoll: journalctl -u keller-watchdog
Pfade relativ zum Repo, wandert mit der SSD auf den Pi 5.
"""
import json
import os
import shutil
import subprocess
import time
import urllib.parse
import urllib.request

REPO = os.environ.get("WATCHDOG_REPO") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.basename(REPO)              # Compose-Projektname = Ordnername (keller-pi)
STATE_DIR = os.environ.get("WATCHDOG_STATE", "/var/lib/keller-watchdog")
STATE_FILE = os.path.join(STATE_DIR, "state.json")
PAUSE_FILE = os.path.join(STATE_DIR, "pause")
VM = "http://127.0.0.1:8428"
FRESH_METRIC = "deye_battery_soc"             # wird im Sekunden-/Minutentakt gelesen
HA = "http://127.0.0.1:8123"

COOLDOWN_CONTAINER = 10 * 60
STALE_RESTART = 5 * 60
COOLDOWN_COLLECTOR = 15 * 60
STALE_PUSH = 30 * 60
COOLDOWN_PUSH = 2 * 3600
STALE_REBOOT = 60 * 60
COOLDOWN_REBOOT = 12 * 3600
MIN_UPTIME_REBOOT = 30 * 60
DISK_CLEAN = 85
DISK_PUSH = 90

now = time.time()


def log(msg):
    print(msg, flush=True)        # landet im Journal (systemd)


DRY = bool(os.environ.get("WATCHDOG_DRY"))   # Test: nur anzeigen, was getan wuerde
MUTATING = {"restart", "up", "start", "reboot", "prune", "--vacuum-size=100M"}


def run(*cmd, timeout=120):
    if DRY and MUTATING & set(cmd):
        log(f"[Test] wuerde ausfuehren: {' '.join(cmd)}")
        return 0, ""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=REPO)
        return p.returncode, p.stdout.strip()
    except Exception as e:
        return 1, str(e)


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE_FILE)


def env_value(key):
    try:
        for line in open(os.path.join(REPO, ".env")):
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def push(st, key, title, msg):
    """Push ueber Home Assistant (wie collector/notify.py): alle Handys + Glocke in HA."""
    if now - st.get("push", {}).get(key, 0) < COOLDOWN_PUSH:
        return
    st.setdefault("push", {})[key] = now
    if DRY:
        log(f"[Test] wuerde pushen: {title} / {msg}")
        return
    token = env_value("HA_TOKEN")
    if not token:
        log("Push nicht moeglich: HA_TOKEN fehlt")
        return
    hdr = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def call(path, data=None):
        req = urllib.request.Request(HA + path, headers=hdr, method="POST" if data is not None else "GET",
                                     data=json.dumps(data).encode() if data is not None else None)
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read() or b"null")

    try:
        svcs = [n for d in call("/api/services") if d["domain"] == "notify"
                for n in d["services"] if n.startswith("mobile_app_")]
        sent = 0
        for s in svcs:
            try:      # ein abgemeldetes Handy darf die anderen nicht aufhalten
                call(f"/api/services/notify/{s}", {"title": title, "message": msg,
                                                    "data": {"url": "http://192.168.178.63/", "group": "keller",
                                                             "push": {"interruption-level": "time-sensitive"}}})
                sent += 1
            except Exception as e:
                log(f"Push an {s} fehlgeschlagen: {e}")
        try:
            call("/api/services/persistent_notification/create",
                 {"notification_id": f"keller_watchdog_{key}", "title": title, "message": msg})
        except Exception as e:
            log(f"Glocke in HA fehlgeschlagen: {e}")
        log(f"Push gesendet: {title} ({sent} von {len(svcs)} Handys)")
        return sent > 0
    except Exception as e:
        log(f"Push fehlgeschlagen: {e}")


def docker_ok():
    rc, _ = run("docker", "info", "--format", "{{.ServerVersion}}", timeout=30)
    return rc == 0


def check_unhealthy(st):
    rc, out = run("docker", "ps", "--filter", f"label=com.docker.compose.project={PROJECT}",
                  "--filter", "health=unhealthy", "--format", "{{.Names}}")
    for name in filter(None, out.splitlines()):
        last = st.setdefault("restart", {}).get(name, 0)
        if now - last < COOLDOWN_CONTAINER:
            log(f"{name} unhealthy, Neustart vor {int(now - last)} s, warte noch")
            continue
        log(f"{name} unhealthy -> Neustart")
        run("docker", "restart", name)
        st["restart"][name] = now


def check_missing(st):
    rc, svcs = run("docker", "compose", "config", "--services")
    if rc != 0:
        log(f"docker compose config fehlgeschlagen: {svcs[:200]}")
        return
    # Nur Dienste OHNE Container (z. B. nach abgebrochenem "compose up") oder "dead".
    # Von Hand gestoppte Container (docker stop) bleiben gestoppt, Abstuerze startet Docker selbst neu.
    rc1, exist = run("docker", "compose", "ps", "-a", "--services")
    rc2, dead = run("docker", "compose", "ps", "-a", "--status", "dead", "--services")
    if rc1 != 0:
        return
    missing = sorted((set(svcs.split()) - set(exist.split())) | set(dead.split()))
    prev = set(st.get("missing", []))
    st["missing"] = missing
    act = [s for s in missing if s in prev]   # erst beim zweiten Durchlauf in Folge eingreifen
    if act:
        log(f"Dienste ohne laufenden Container: {act} -> docker compose up -d")
        rc, out = run("docker", "compose", "up", "-d", "--no-build", "--no-recreate", *act, timeout=600)
        if rc != 0:
            log(f"compose up fehlgeschlagen: {out[-300:]}")
            push(st, "compose", "Keller-Pi: Dienst startet nicht", f"{', '.join(act)} startet nicht von selbst.")


def last_sample_age():
    """Sekunden seit dem letzten Wert von FRESH_METRIC, None = VictoriaMetrics nicht erreichbar."""
    q = urllib.parse.urlencode({"query": f"time() - tlast_over_time({FRESH_METRIC}[3h])"})
    try:
        with urllib.request.urlopen(f"{VM}/api/v1/query?{q}", timeout=15) as r:
            res = json.load(r)["data"]["result"]
    except Exception as e:
        log(f"VictoriaMetrics-Abfrage fehlgeschlagen: {e}")
        return None
    return float(res[0]["value"][1]) if res else 3 * 3600.0


def uptime():
    with open("/proc/uptime") as f:
        return float(f.read().split()[0])


def check_fresh(st):
    age = last_sample_age()
    if age is None:
        return   # VictoriaMetrics selbst gestoert: das heilt der Healthcheck-Neustart
    st["data_age"] = int(age)
    if age < STALE_RESTART:
        if st.get("stale_restarts"):
            log(f"Daten wieder frisch ({int(age)} s)")
            if st.get("pushed_stale"):
                push(st, "fresh", "✅ Keller-Pi: Daten laufen wieder", "Deye-Werte werden wieder gespeichert.")
        st["stale_restarts"] = 0
        st["pushed_stale"] = False
        return
    log(f"Letzter Deye-Wert vor {int(age)} s")
    rc, cid = run("docker", "compose", "ps", "-a", "-q", "collector")
    rc, status = run("docker", "inspect", "-f", "{{.State.Status}}", cid) if cid else (1, "fehlt")
    if status == "exited":
        # Von Hand gestoppt (z. B. fuer einen direkten RS485-Test): erinnern, nach 2 h wieder starten.
        if age >= STALE_PUSH:
            push(st, "stopped", "⚠️ Keller-Pi: Sammler ist gestoppt",
                 f"Seit {int(age // 60)} min keine Deye-Werte, der Sammler wurde angehalten. "
                 "Er startet nach 2 h automatisch wieder.")
            st["pushed_stale"] = True
        if age >= 2 * 3600 and now - st.get("restart", {}).get("collector", 0) >= COOLDOWN_COLLECTOR:
            log("Sammler seit 2 h gestoppt -> wieder starten")
            run("docker", "compose", "start", "collector")
            st.setdefault("restart", {})["collector"] = now
        return
    if now - st.get("restart", {}).get("collector", 0) >= COOLDOWN_COLLECTOR:
        log("Keine frischen Daten -> Sammler neu starten")
        run("docker", "compose", "restart", "collector")
        st.setdefault("restart", {})["collector"] = now
        st["stale_restarts"] = st.get("stale_restarts", 0) + 1
    if age >= STALE_PUSH:
        push(st, "stale", "⚠️ Keller-Pi: keine neuen Wechselrichter-Daten",
             f"Seit {int(age // 60)} min keine Deye-Werte. Sammler wurde {st.get('stale_restarts', 0)}x neu gestartet.")
        st["pushed_stale"] = True
    if (age >= STALE_REBOOT and st.get("stale_restarts", 0) >= 3
            and now - st.get("reboot", 0) >= COOLDOWN_REBOOT and uptime() >= MIN_UPTIME_REBOOT):
        log("Seit 60 min keine Daten trotz 3 Sammler-Neustarts -> Pi neu starten")
        st["reboot"] = now
        save_state(st)
        run("systemctl", "reboot")


def check_disk(st):
    du = shutil.disk_usage(REPO)
    pct = du.used * 100 / du.total
    st["disk_pct"] = round(pct, 1)
    if pct >= DISK_CLEAN and now - st.get("cleaned", 0) > 6 * 3600:
        log(f"SSD {pct:.0f} % voll -> alte Images und Logs aufraeumen")
        run("docker", "image", "prune", "-f", timeout=600)
        run("docker", "builder", "prune", "-f", timeout=600)
        run("journalctl", "--vacuum-size=100M")
        st["cleaned"] = now
    if pct >= DISK_PUSH:
        push(st, "disk", "⚠️ Keller-Pi: SSD fast voll", f"Belegt: {pct:.0f} %. Bitte aufraeumen lassen.")


def pi_status():
    """Zustand fuer den Dashboard-Reiter "Pi" in den Arbeitsspeicher schreiben (ops/pi-status.py)."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("pi_status", os.path.join(REPO, "ops", "pi-status.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.collect(now)
    except Exception as e:   # darf die Selbstheilung nie stoeren
        log(f"pi_status: {e}")


def bericht():
    """Lesbarer Bericht fuer den gekapselten Pi-Zugang (ops/bericht.py)."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("bericht", os.path.join(REPO, "ops", "bericht.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.schreiben()
    except Exception as e:   # darf die Selbstheilung nie stoeren
        log(f"bericht: {e}")


def keller_failsafe():
    """Keller-Relais (Pumpe, Lüfter) aus, wenn der Dienst "keller" nicht läuft.

    Normal schaltet der Dienst beim Beenden selbst ab. Stirbt er hart, bleiben die Pins sonst im letzten
    Zustand; die Pumpe soll aber nur Strom haben, solange die Überwachung läuft (fail-safe).
    Läuft auch im Wartungsmodus (pause), weil es Sicherheit ist und keine Heilung.
    """
    f = "/run/keller-pi/keller-outputs.json"
    try:
        outs = json.load(open(f)).get("outputs") or []
    except (OSError, ValueError):
        return
    r = subprocess.run(["docker", "ps", "-q", "--filter", "label=com.docker.compose.service=keller",
                        "--filter", "status=running"], capture_output=True, text=True, timeout=30)
    if r.returncode != 0 or r.stdout.strip():
        return
    for pin in outs:
        log(f"Dienst keller laeuft nicht -> GPIO {pin} aus")
        if not DRY:
            subprocess.run(["pinctrl", "set", str(int(pin)), "op", "dl"], timeout=10)


def check_sources(st):
    """Externe Quellen des Energie-Leitstands (Gasspeicher, Netzeingriffe, Boersenpreise ...). Die Web-App versucht es
    selbst alle 15 min erneut und zeigt in der Kachel den letzten Stand. Push erst, wenn eine Quelle seit 24 h
    und mindestens zweimal in Folge (bzw. 6 Versuchen ohne jeden Erfolg) nicht geht, hoechstens einmal je Cooldown."""
    try:
        with urllib.request.urlopen("http://127.0.0.1/api/grid/health", timeout=15) as r:
            srcs = json.loads(r.read()).get("sources", [])
    except Exception as e:
        log(f"check_sources: Web-App nicht erreichbar ({e})")
        return
    for x in srcs:
        bad = x.get("ok") is False and (((x.get("fail_h", x.get("age_h")) or 0) >= 24 and x.get("fails", 0) >= 2) or (x.get("last_ok") is None and x.get("fails", 0) >= 6))
        if bad:
            push(st, "src_" + x["name"], f"⚠️ Keller-Pi: Datenquelle {x['name']} fällt aus",
                 f"Seit {x.get('age_h') or '?'} h keine neuen Daten ({x.get('error') or 'Fehler'}). Die Anzeige zeigt den letzten Stand.")


DATACHECK_MAX_AGE_H = 54      # normal 6 bis 30 h; darueber ist der taegliche Datencheck zweimal ausgefallen


def check_data(st):
    """Ergebnis des taeglichen Datenchecks (web/datencheck.py) melden. Derselbe Befund wird nur einmal gepusht,
    erst wieder, wenn etwas Neues dazukommt oder er zwischendurch weg war."""
    try:
        with urllib.request.urlopen("http://127.0.0.1/api/datencheck", timeout=15) as r:
            d = json.loads(r.read())
    except Exception as e:
        log(f"check_data: Web-App nicht erreichbar ({e})")
        return
    items = {a["id"]: a["text"] for a in d.get("alerts") or []}
    age = d.get("age_h")
    if age is None:           # noch nie ein Ergebnis: ab dem ersten Mal zaehlen, damit auch das irgendwann auffaellt
        age = (now - st.setdefault("data_wait", now)) / 3600
    else:
        st.pop("data_wait", None)
    if age > DATACHECK_MAX_AGE_H:
        items = {"check": f"Der taegliche Datencheck hat seit {age / 24:.0f} Tagen kein Ergebnis geliefert."}
    known = [i for i in st.get("data_known", []) if i in items]     # verschwundene Befunde vergessen
    new = [i for i in items if i not in known]
    if new:
        more = f" (und {len(new) - 3} weitere)" if len(new) > 3 else ""
        if push(st, "data", "⚠️ Keller-Pi: auffällige Messwerte",
                " · ".join(items[i] for i in new[:3]) + more + ". Einzelheiten im Reiter Pi, Karte Datencheck."):
            known += new
    st["data_known"] = known


def main():
    os.makedirs(STATE_DIR, exist_ok=True)
    try:
        keller_failsafe()
    except Exception as e:   # darf die Selbstheilung nie stoeren
        log(f"keller_failsafe: {e}")
    pi_status()
    if os.path.exists(PAUSE_FILE):
        log(f"Pausiert ({PAUSE_FILE} vorhanden), keine Eingriffe")
        return
    st = load_state()
    st["last_run"] = now
    try:
        if not docker_ok():
            if now - st.get("restart", {}).get("docker", 0) >= COOLDOWN_CONTAINER:
                log("Docker antwortet nicht -> docker neu starten")
                run("systemctl", "restart", "docker", timeout=300)
                st.setdefault("restart", {})["docker"] = now
            return
        for step in (check_unhealthy, check_missing, check_fresh, check_disk, check_sources, check_data):
            try:
                step(st)
            except Exception as e:   # ein Pruefschritt darf die anderen nicht stoppen
                log(f"{step.__name__}: {e}")
    finally:
        save_state(st)


if __name__ == "__main__":
    try:
        main()
    finally:
        bericht()       # zuletzt, damit er die Selbstheilung nie aufhaelt; auch waehrend einer Wartungspause
