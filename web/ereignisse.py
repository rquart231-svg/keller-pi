"""Besondere Ereignisse und Zustände für die Startseite.

1. Pi-Zustand: liest /app/pistatus/status.json (schreibt der Host-Watchdog jede Minute, nur im RAM)
   und macht daraus Meldungen wie "Pi heiß", "Pi drosselt", "SSD fast voll", "Dienst gestört".
2. Keller (Platzhalter für Lüfter, Pumpe, Wassersensor, BME280): liest die Tabelle `latest` mit
   source = "keller". Solange es dort nichts gibt, erscheint auch nichts.

   Vertrag für die Keller-Software (Metriken in `latest`, source "keller"):
     water_alarm   0/1   Wasserfühler nass (bis Quittierung 1)
     pump_locked   0/1   Gartenpumpe gesperrt (Relais aus wegen Wasser oder von Hand)
     pump_on       0/1   Pumpe hat Strom (Relais an)
     fan_on        0/1   Kellerlüfter läuft
     fan_auto      0/1   Lüfter läuft automatisch (1) oder von Hand (0)
     humidity      %     relative Feuchte Keller (BME280)
     temp          °C    Temperatur Keller (BME280)
     sensor_ok     0/1   BME280 antwortet
     dehum_on      0/1   Entfeuchter (Relais 3), optional
   Meldet die Keller-Software selbst Ereignisse (Tabelle events, source "keller"), werden diese wie
   alle anderen gezeigt und die Meldungen aus den Metriken unten entfallen, damit nichts doppelt steht.

Jede Meldung: level rot/gelb/info, text, todo, key, optional view (Reiter, der sich beim Antippen öffnet).
Jeder Zustand: icon, text, sub, tone (ok/an/warn/bad), key.
"""
import json
import os
import time

PI_FILE = os.environ.get("PISTATUS_FILE", "/app/pistatus/status.json")


def _pi():
    try:
        with open(PI_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def pi_warnings(warn):
    """Meldungen zum Pi selbst. Grenzen aus config/app.yaml warn.pi_*."""
    d = _pi()
    if d is None:
        return []
    w = []
    n = d.get("now") or {}
    age = time.time() - n.get("ts", 0)
    if age > 600:
        w.append({"level": "gelb", "key": "pi_age", "view": "pi",
                  "text": f"Pi-Zustand seit {int(age // 60)} Minuten nicht aktuell",
                  "todo": "Der Watchdog liefert keine Werte. Auf dem Pi prüfen: systemctl status keller-watchdog.timer"})
        return w
    t, warm, hot = n.get("temp"), warn.get("pi_temp_warm_c", 70), warn.get("pi_temp_hot_c", 80)
    if t is not None and t >= hot:
        w.append({"level": "rot", "key": "pi_temp", "view": "pi",
                  "text": f"Raspberry Pi sehr heiß: {t:.0f} °C".replace(".", ","),
                  "todo": "Ab 85 °C bremst der Pi stark und die Steuerung wird langsam. Lüfter am Pi und Luft im Gehäuse prüfen."})
    elif t is not None and t >= warm:
        w.append({"level": "gelb", "key": "pi_temp", "view": "pi",
                  "text": f"Raspberry Pi warm: {t:.0f} °C".replace(".", ","),
                  "todo": "Noch unkritisch. Steigt es weiter, Lüfter am Pi prüfen."})
    if t is not None and t >= 60 and n.get("fan_rpm") == 0:
        w.append({"level": "gelb", "key": "pi_fan", "view": "pi", "text": "Lüfter am Pi steht",
                  "todo": f"Pi hat {t:.0f} °C, der Lüfter dreht aber nicht. Stecker am Lüfteranschluss prüfen."})
    th = n.get("throttled") or {}
    if th.get("now") and not ("Unterspannung" not in th["now"]
                                  and any(x["key"] == "pi_temp" and x["level"] == "rot" for x in w)):
        under = "Unterspannung" in th["now"]
        w.append({"level": "rot", "key": "pi_throttled", "view": "pi",
                  "text": "Pi drosselt gerade: " + ", ".join(th["now"]),
                  "todo": "Netzteil oder Kabel prüfen (offizielles 27-W-Netzteil)." if under
                  else "Der Pi ist zu heiß und bremst sich selbst. Lüfter prüfen."})
    for k, x in (n.get("disks") or {}).items():
        pct, name = x.get("pct", 0), "SSD" if k == "ssd" else "Medienplatte"
        lim = (85, 95) if k == "ssd" else (95, 99)
        if pct >= lim[0]:
            w.append({"level": "rot" if pct >= lim[1] else "gelb", "key": f"pi_disk_{k}", "view": "pi",
                      "text": f"{name} fast voll: {pct:.0f} %",
                      "todo": f"Noch {x.get('free_gb', 0):.0f} GB frei." + (
                          " Läuft die SSD voll, speichert der Pi keine Messwerte mehr." if k == "ssd" else "")})
    if (n.get("mem") or 0) >= 92:
        w.append({"level": "gelb", "key": "pi_mem", "view": "pi", "text": f"Arbeitsspeicher knapp: {n['mem']:.0f} %",
                  "todo": "Ein Dienst braucht ungewöhnlich viel, siehe Reiter Pi unter Dienste."})
    bad = [c["name"] for c in d.get("containers") or []
           if (c.get("state") not in ("running", "exited")) or c.get("health") == "unhealthy"]
    if bad:
        w.append({"level": "rot", "key": "pi_services", "view": "pi", "text": "Dienst gestört: " + ", ".join(bad),
                  "todo": "Die Selbstheilung startet ihn neu. Steht das länger als 10 Minuten da, bitte melden."})
    return w


def keller(conn_cursor, open_events):
    """Meldungen und Zustände aus den Keller-Sensoren (Platzhalter bis die Keller-Software läuft)."""
    try:
        conn_cursor.execute("SELECT metric, value, ts FROM latest WHERE source='keller'")
        rows = {r["metric"]: r for r in conn_cursor.fetchall()}
    except Exception:
        return [], []
    if not rows:
        return [], []
    v = {k: r["value"] for k, r in rows.items()}
    newest = max(r["ts"] for r in rows.values())
    from datetime import datetime
    stale = (datetime.now() - newest).total_seconds() > 600
    own_events = any(e["source"] == "keller" for e in open_events)
    w, s = [], []
    if not own_events:
        if v.get("water_alarm") == 1:
            w.append({"level": "rot", "key": "keller_water",
                      "text": "Wasser im Keller! Gartenpumpe ist gesperrt",
                      "todo": "Keller ansehen und Ursache beheben. Die Pumpe bleibt aus, bis du den Alarm quittierst."})
        elif v.get("pump_locked") == 1:
            w.append({"level": "gelb", "key": "keller_pump",
                      "text": "Gartenpumpe ist gesperrt",
                      "todo": "Kein Wasser mehr gemeldet. Zum Freigeben den Alarm quittieren."})
        if v.get("sensor_ok") == 0:
            w.append({"level": "gelb", "key": "keller_sensor", "text": "Kellersensor (Feuchte/Temperatur) antwortet nicht",
                      "todo": "Kabel am BME280 prüfen. Der Lüfter läuft so lange nicht automatisch."})
        if stale:
            w.append({"level": "gelb", "key": "keller_stale",
                      "text": f"Keine Kellerwerte seit {int((datetime.now() - newest).total_seconds() // 60)} Minuten",
                      "todo": "Die Keller-Steuerung auf dem Pi läuft nicht. Die Pumpe ist dann sicherheitshalber aus."})
    hum, tmp = v.get("humidity"), v.get("temp")
    clima = " · ".join(x for x in (
        f"{tmp:.1f} °C".replace(".", ",") if tmp is not None else "",
        f"{hum:.0f} % Feuchte" if hum is not None else "") if x)
    if v.get("water_alarm") == 1:
        s.append({"key": "pump", "icon": "🚱", "tone": "bad", "text": "Pumpe gesperrt", "sub": "Wasseralarm"})
    elif v.get("pump_locked") == 1:
        s.append({"key": "pump", "icon": "🚱", "tone": "warn", "text": "Pumpe gesperrt", "sub": "wartet auf Quittierung"})
    if v.get("fan_on") == 1:
        s.append({"key": "fan", "icon": "🌀", "tone": "an", "text": "Kellerlüftung läuft",
                  "sub": ("automatisch" if v.get("fan_auto", 1) == 1 else "von Hand") + (" · " + clima if clima else "")})
    if v.get("dehum_on") == 1:
        s.append({"key": "dehum", "icon": "💧", "tone": "an", "text": "Entfeuchter läuft", "sub": clima})
    return w, s
