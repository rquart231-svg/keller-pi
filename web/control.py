"""Akku-Steuerung: berechnet die Soll-Reserve und nimmt Knopfdruecke entgegen. Schreibt NICHT selbst an den WR.

Arbeitsteilung (nur EIN Prozess am RS485-Bus):
- Web (diese Datei): rechnet alle 5 min die Soll-Reserve aus den Regeln (Monat, Unwetter, Vollladung, Notfall-Boden)
  und legt sie mit Zeitstempel in der Tabelle `control` ab. Knopf "Akku mit Netz laden" legt dort eine Anfrage ab.
- Sammler (collector/control.py): liest die Tabelle, prueft alles noch einmal gegen feste Grenzen und schreibt
  nur dann an den WR, wenn config/app.yaml control.mode = "aktiv" ist. Sonst zeigt er nur an, was er tun wuerde.

Faellt der Pi aus, bleibt im WR der zuletzt geschriebene Stand. Die Regeln dazu stehen im Reiter Details -> Regeln.
"""
import json
import threading
import time
from datetime import datetime, timedelta

import pymysql
import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import energy
import plan
from energy import TZ, cfg

router = APIRouter(prefix="/api/control")
BRIGHTSKY = "https://api.brightsky.dev"
SEVERE = ("severe", "extreme")                      # DWD-Stufen "Unwetter" und "extremes Unwetter"
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
KEYWORDS = ("ORKAN", "STURM", "GLATTEIS", "SCHNEE", "GEWITTER", "FROST")   # dazu: diese Ereignisse ab "moderate"


def ccfg():
    c = cfg().get("control") or {}
    return {
        "mode": c.get("mode", "anzeigen"),
        "min_pct": c.get("min_pct", 15), "max_pct": c.get("max_pct", 100),
        "floor_pct": c.get("floor_pct", 12), "floor_target_pct": c.get("floor_target_pct", 15),
        "weather_pct": c.get("weather_pct", 100), "weather_max_h": c.get("weather_max_h", 48),
        "full_months": c.get("full_months", [3, 4, 5, 6, 7, 8, 9, 10]),
        "full_min_pv_kwh": c.get("full_min_pv_kwh", 25), "full_every_days": c.get("full_every_days", 30),
        "grid_targets": c.get("grid_targets", [50, 80, 100]), "grid_max_normal_pct": c.get("grid_max_normal_pct", 80),
        "max_writes_day": c.get("max_writes_day", 20), "stale_min": c.get("stale_min", 30),
        "smart": c.get("smart", True), "outage_days": c.get("outage_days", 2),
        "outage_load_factor": c.get("outage_load_factor", 0.5), "pv_trust": c.get("pv_trust", 0.5),
        "smart_min_pct": c.get("smart_min_pct", 30),
    }


# --------------------------------------------------------------------------- Tabelle
def _db():
    import os
    return pymysql.connect(host=os.environ.get("DB_HOST", "localhost"), user=os.environ["MARIADB_USER"],
                           password=os.environ["MARIADB_PASSWORD"], database=os.environ["MARIADB_DATABASE"],
                           cursorclass=pymysql.cursors.DictCursor, autocommit=True)


def _ensure(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS control (
        k VARCHAR(32) NOT NULL PRIMARY KEY, v TEXT NOT NULL, ts DATETIME(3) NOT NULL) ENGINE=InnoDB""")


def kv_get(keys):
    with _db() as c, c.cursor() as cur:
        _ensure(cur)
        cur.execute("SELECT k, v, ts FROM control WHERE k IN (%s)" % ",".join(["%s"] * len(keys)), keys)
        return {r["k"]: {**json.loads(r["v"]), "_ts": r["ts"].timestamp()} for r in cur.fetchall()}


def kv_set(k, v):
    with _db() as c, c.cursor() as cur:
        _ensure(cur)
        cur.execute("INSERT INTO control (k, v, ts) VALUES (%s,%s,NOW(3)) ON DUPLICATE KEY UPDATE v=VALUES(v), ts=VALUES(ts)",
                    (k, json.dumps(v)))


def latest(*metrics):
    with _db() as c, c.cursor() as cur:
        cur.execute("SELECT metric, value FROM latest WHERE source='deye' AND metric IN (%s)" % ",".join(["%s"] * len(metrics)),
                    metrics)
        return {r["metric"]: r["value"] for r in cur.fetchall()}


# --------------------------------------------------------------------------- Regeln
def weather_alert():
    """Aktive DWD-Warnung fuer den Standort, die eine hoehere Reserve rechtfertigt (oder None)."""
    w = cfg().get("weather", {})
    r = requests.get(f"{BRIGHTSKY}/alerts", timeout=15,
                     params={"lat": w.get("lat", 52.7265), "lon": w.get("lon", 13.6394), "tz": "Europe/Berlin"})
    r.raise_for_status()
    now = datetime.now(TZ)
    for a in r.json().get("alerts", []):
        ev = (a.get("event_de") or a.get("event_en") or "").upper()
        sev = a.get("severity") or ""
        if sev in SEVERE or (sev == "moderate" and any(k in ev for k in KEYWORDS)):
            exp = datetime.fromisoformat(a["expires"]) if a.get("expires") else now + timedelta(hours=24)
            return {"event": a.get("event_de") or ev, "severity": sev, "expires": exp.timestamp(),
                    "headline": a.get("headline_de") or ""}
    return None


_FULL = {"t": 0, "ts": None}


def last_full_days():
    """Tage seit der Akku zuletzt 99 % oder mehr hatte (aus dem Verlauf), None = nie.
    Volle Tabelle nur einmal je Stunde lesen, danach nur die Zeilen seit dem letzten Treffer (wachsende Tabelle)."""
    if time.time() - _FULL["t"] > 3600:
        with _db() as c, c.cursor() as cur:
            if _FULL["ts"] is None:
                cur.execute("SELECT MAX(ts) t FROM measurements WHERE source='deye' AND metric='battery_soc' AND value>=99")
            else:
                cur.execute("SELECT MAX(ts) t FROM measurements WHERE source='deye' AND metric='battery_soc' AND value>=99 "
                            "AND ts>%s", (_FULL["ts"],))
            t = cur.fetchone()["t"]
        _FULL.update(t=time.time(), ts=t or _FULL["ts"])
    t = _FULL["ts"]
    return None if t is None else (datetime.now() - t).days


def pv_today_kwh():
    now = datetime.now(TZ)
    end = now.replace(hour=23, minute=59).timestamp()
    return sum(v for t, v in plan.pv_forecast_slots().items() if now.timestamp() <= t <= end)


def smart_reserve(c, base, now, pv_slots=None):
    """Monatsreserve als Obergrenze, abgesenkt um das, was die Sonne der naechsten 48 h bei einem Stromausfall nachliefert.
    Rueckgabe (pct, Erklaerung, Einzelwerte)."""
    bat = cfg().get("battery", {})
    cap, low = bat.get("capacity_kwh", 20.48), bat.get("offgrid_min_soc", 20)
    day = plan.month_day_kwh(now.month, now.year)
    need = day * c["outage_load_factor"] * c["outage_days"]
    slots = pv_slots if pv_slots is not None else plan.pv_forecast_slots()
    t0 = now.timestamp()
    pv = sum(v for t, v in slots.items() if t0 <= t < t0 + c["outage_days"] * 86400) * c["pv_trust"]
    kwh = max(0.0, need - pv)
    pct = int(round(low + kwh / cap * 100))
    # Platz fuer morgen: der Sonnenueberschuss von morgen (volle Prognose minus Tagverbrauch) muss ganz in den Akku passen
    tm = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    pv_tm = sum(v for t, v in slots.items() if tm <= t < tm + 86400)
    surplus = max(0.0, pv_tm - day * 0.6)            # ca. 60 % des Verbrauchs fallen tagsueber an
    room_max = max(0, int(100 - surplus / cap * 100))
    # Boden: 30 % (eine Nacht). Deckt die Sonne den Stromausfall-Bedarf allein (kwh == 0), darf der Akku bis
    # Sonnenaufgang bis auf min_pct (15 %) leer werden, damit abends und nachts kein Netzstrom gekauft wird.
    floor = c["min_pct"] if kwh <= 0 else c["smart_min_pct"]
    pct = min(base, room_max, max(floor, pct))
    pct = max(pct, min(base, floor), c["min_pct"])
    info = {"bedarf_kwh": round(need, 1), "sonne_kwh": round(pv, 1), "akku_kwh": round(kwh, 1),
            "ueberschuss_morgen_kwh": round(surplus, 1), "platz_max_pct": room_max, "pct": pct}
    why = (f"Kluge Reserve {pct} %: Stromausfall {c['outage_days']} Tage im Sparbetrieb braucht {need:.0f} kWh, "
           f"die Sonne bringt sicher etwa {pv:.0f} kWh, der Akku muss {kwh:.0f} kWh halten (Monatsgrenze {base} %)")
    if room_max < base:
        why += (f". Morgen kommen {surplus:.0f} kWh Sonnenüberschuss, dafür bleibt Platz (höchstens {room_max} %)" if room_max >= pct
                else f". Morgen kommen {surplus:.0f} kWh Sonnenüberschuss, deshalb so tief wie erlaubt")
    return pct, why, info


def compute(state=None):
    """Soll-Reserve nach den Regeln. Rueckgabe: dict mit pct, rule, why, until (Unix) und den Einzelpruefungen."""
    c, now = ccfg(), datetime.now(TZ)
    state = state or {}
    base = plan.reserve_for(now.month)
    out = {"pct": base, "rule": "monat", "why": f"Monatsreserve {MONATE[now.month - 1]}: {base} %", "until": None,
           "base": base, "checks": {}, "t": time.time()}
    if c["smart"]:
        # einmal am Tag um 15 Uhr neu rechnen (vor dem Abend, nach der Sonne): hoechstens ein Schreibvorgang am Tag
        k = state.get("klug") or {}
        if not k or k.get("base") != base or (k.get("day") != now.strftime("%Y-%m-%d") and now.hour >= 15):
            try:
                pct, why, info = smart_reserve(c, base, now)
                k = {"day": now.strftime("%Y-%m-%d"), "base": base, "pct": pct, "why": why, "info": info}
            except Exception as e:
                out["checks"]["klug"] = {"fehler": str(e)[:120]}
                k = {}
        if k:
            out["klug"] = k
            out["checks"]["klug"] = k["info"]
            out.update(pct=k["pct"], rule="klug", why=k["why"])
    # Unwetter: hoehere Reserve, hoechstens weather_max_h ab Beginn
    try:
        al = weather_alert()
        out["checks"]["unwetter"] = al
        if al:
            start = state.get("weather_since") or time.time()
            until = min(al["expires"], start + c["weather_max_h"] * 3600)
            out["weather_since"] = start
            if time.time() < until and c["weather_pct"] > out["pct"]:
                out.update(pct=c["weather_pct"], rule="unwetter", until=until,
                           why=f"DWD-Warnung „{al['event']}“: Reserve {c['weather_pct']} % bis "
                               f"{datetime.fromtimestamp(until, TZ).strftime('%d.%m. %H:%M')}")
    except Exception as e:
        out["checks"]["unwetter"] = {"fehler": str(e)[:120]}
    # Vollladung zum BMS-Abgleich: einmal je full_every_days, nur in sonnigen Monaten, nur mit genug PV
    try:
        days = last_full_days()
        out["checks"]["voll_vor_tagen"] = days
        if now.month in c["full_months"] and (days is None or days >= c["full_every_days"]) and 9 <= now.hour < 16:
            pv = pv_today_kwh()
            out["checks"]["pv_rest_heute_kwh"] = round(pv, 1)
            if pv >= c["full_min_pv_kwh"] and out["pct"] < 100:
                out.update(pct=100, rule="vollladung", until=now.replace(hour=18, minute=0).timestamp(),
                           why=f"Monatliche Vollladung (BMS-Abgleich): heute {pv:.0f} kWh PV erwartet, Reserve 100 % bis 18 Uhr")
    except Exception as e:
        out["checks"]["vollladung"] = {"fehler": str(e)[:120]}
    out["pct"] = max(c["min_pct"], min(c["max_pct"], int(out["pct"])))
    return out


def _loop():
    while True:
        try:
            prev = kv_get(["soll"]).get("soll", {})
            kv_set("soll", compute(prev))
        except Exception as e:
            print("control:", e, flush=True)
        time.sleep(300)


threading.Thread(target=_loop, daemon=True, name="control").start()


# --------------------------------------------------------------------------- API
class Charge(BaseModel):
    target: int


def _ist():
    keys = [f"x_work_mode_program_{i}_{k}" for i in range(1, 7) for k in ("soc", "time", "charging")]
    v = latest("battery_soc", "x_settings_battery_grid_charging", *keys)
    slots = [{"start": int(v.get(f"x_work_mode_program_{i}_time", 0)), "soc": v.get(f"x_work_mode_program_{i}_soc"),
              "netz": int(v.get(f"x_work_mode_program_{i}_charging") or 0) & 1} for i in range(1, 7)]
    return {"soc": v.get("battery_soc"), "netzladen": v.get("x_settings_battery_grid_charging"), "fenster": slots}


@router.get("")
def get():
    s = kv_get(["soll", "grid", "status"])
    return {"mode": ccfg()["mode"], "cfg": ccfg(), "soll": s.get("soll"), "grid": s.get("grid"),
            "status": s.get("status"), "ist": _ist(), "rules": rules()}


@router.post("/gridcharge")
def gridcharge(body: Charge):
    c = ccfg()
    if body.target not in c["grid_targets"]:
        raise HTTPException(400, f"Ziel nur {c['grid_targets']} %")
    if body.target > c["grid_max_normal_pct"] and (kv_get(["soll"]).get("soll") or {}).get("rule") != "unwetter":
        raise HTTPException(400, f"Über {c['grid_max_normal_pct']} % aus dem Netz nur bei Unwetterwarnung")
    kv_set("grid", {"active": True, "target": body.target, "requested": time.time()})
    return {"ok": True, "mode": c["mode"]}


@router.post("/gridcharge/stop")
def gridcharge_stop():
    kv_set("grid", {"active": False, "stopped": time.time()})
    return {"ok": True}


# --------------------------------------------------------------------------- Regeln als Text (Reiter Details -> Regeln)
def rules():
    c, mon = ccfg(), plan.pcfg().get("reserve_monthly_pct", [70, 70, 50, 35, 20, 20, 20, 20, 35, 50, 70, 70])
    bat = cfg().get("battery", {})
    wr = latest("x_settings_battery_shutdown_soc", "x_settings_battery_restart_soc", "x_settings_battery_max_charging_current")
    f = lambda k, d: int(wr[k]) if k in wr else d
    names = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
    mode_txt = {"aus": "Aus: Der Pi berechnet und schreibt nichts.",
                "anzeigen": "Nur anzeigen: Der Pi berechnet die Werte und zeigt, was er schreiben würde. Am Wechselrichter ändert sich nichts.",
                "aktiv": "Aktiv: Der Pi schreibt die Reserve und das Netzladen an den Wechselrichter."}.get(c["mode"], c["mode"])
    return [
        {"title": "Grundsatz", "items": [
            "Der Akku wird nur mit Sonnenstrom geladen. Netzladen ist aus, außer beim Notfall-Boden oder wenn du es per Knopf startest.",
            "Der Wechselrichter entscheidet selbst. Der Pi gibt ihm nur die Reserve je Zeitfenster vor und braucht keinen Dauerkontakt.",
            f"Betriebsart der Steuerung: {mode_txt}"]},
        {"title": "Fest im Wechselrichter (gilt auch ohne Pi)", "items": [
            f"Abschalten bei {f('x_settings_battery_shutdown_soc', bat.get('min_soc', 10))} %: darunter nimmt der Wechselrichter nichts mehr aus dem Akku.",
            f"Neustart nach einer Notstrom-Abschaltung erst bei {f('x_settings_battery_restart_soc', 40)} % (vom WR gelesen).",
            f"Max. Lade- und Entladestrom {f('x_settings_battery_max_charging_current', 200)} A (Empfehlung Deye: Ah × 50 %).",
            "In den 6 Zeitfenstern ist der Netz-Haken aus. Der Wechselrichter lädt dann nie planmäßig aus dem Netz.",
            "Fällt der Pi aus, bleibt die zuletzt geschriebene Reserve stehen. Zu hoch kostet etwas Geld, zu niedrig etwas Notstrom. Dem Akku schadet beides nicht."]},
        {"title": "Reserve je Monat (Untergrenze beim Entladen)", "table": [[names[i], f"{mon[i]} %"] for i in range(12)],
         "items": ["Unter die Reserve gibt der Akku nichts ans Haus ab. Solarstrom lädt darüber immer weiter.",
                   "Liegt der Akku unter der Reserve, wird er nur mit Sonne aufgefüllt, nicht aus dem Netz.",
                   f"Über {c['grid_max_normal_pct']} % lädt nur die Sonne. Das lohnt sich immer, weil der Solar-Verkauf aus ist und der Strom sonst verloren ginge. Aus dem Netz geht es über {c['grid_max_normal_pct']} % nur bei Unwetter."]},
        {"title": "Kluge Reserve (Sonnenprognose)", "items": [
            "Die Monatsreserve ist die Obergrenze. Der Pi rechnet einmal am Tag um 15 Uhr, ob er sie für die Nacht und den nächsten Tag senken kann.",
            f"Rechnung: Ein Stromausfall von {c['outage_days']} Tagen im Sparbetrieb ({int(c['outage_load_factor'] * 100)} % vom normalen Verbrauch) braucht so viel Strom. "
            f"Davon zieht der Pi die Hälfte der Sonnenprognose für die nächsten {c['outage_days'] * 24} Stunden ab. Den Rest muss der Akku als Reserve halten.",
            f"Kommt viel Sonne, sinkt die Reserve und der Akku versorgt mehr das Haus. Kommt wenig Sonne, bleibt die Monatsreserve. Nie unter {c['smart_min_pct']} % (eine Nacht). Deckt die halbe Sonnenprognose einen Stromausfall allein ab, darf der Akku bis Sonnenaufgang bis {c['min_pct']} % leer werden.",
            "Platz für morgen: Der Sonnenüberschuss von morgen (volle Prognose minus Tagverbrauch) muss ganz in den Akku passen. Die Reserve wird so weit gesenkt, dass nichts verschenkt wird, aber nie unter die Mindestgrenze.",
            "Klappt die Prognose nicht, gilt einfach die Monatsreserve."]},
        {"title": "Unwetter", "items": [
            f"Bei einer DWD-Warnung der Stufe Unwetter oder höher, oder bei Sturm, Glatteis, Schnee, Gewitter oder Frost ab Stufe „markant“: Reserve {c['weather_pct']} %.",
            f"Gilt bis zum Ende der Warnung, höchstens {c['weather_max_h']} Stunden, danach automatisch zurück zur Monatsreserve.",
            "Auch hier lädt nur die Sonne. Wer vorher voll laden will, nimmt den Knopf „Mit Netz laden“."]},
        {"title": "Monatliche Vollladung (BMS-Abgleich)", "items": [
            f"Einmal alle {c['full_every_days']} Tage soll der Akku 100 % erreichen, damit das BMS den Ladestand neu abgleicht.",
            f"Nur {', '.join(names[m - 1] for m in c['full_months'])}, nur an einem Tag mit mindestens {c['full_min_pv_kwh']} kWh Sonnenprognose, nur mit Sonne.",
            "An dem Tag steht die Reserve von 9 bis 18 Uhr auf 100 %. Im Winter fällt die Vollladung meist aus, das ist in Ordnung."]},
        {"title": "Knopf „Akku mit Netz laden“ (Seite Schalten)", "items": [
            f"Ziel wählbar: {', '.join(str(x) for x in c['grid_targets'])} %.",
            "Der Pi schaltet Netzladen ein und setzt den Netz-Haken nur im gerade laufenden Zeitfenster (höchstens 4 Stunden).",
            f"Über {c['grid_max_normal_pct']} % lädt der Knopf nur, wenn sich das lohnt: bei einer aktiven Unwetterwarnung. Sonst sind höchstens {c['grid_max_normal_pct']} % wählbar.",
            "Ende: Ziel erreicht, Zeitfenster vorbei oder Knopf „Stopp“. Endet das Zeitfenster, hört der Wechselrichter auch ohne Pi auf.",
            "Danach setzt der Pi alles zurück auf Netzladen aus.",
            "Offener Punkt: Fällt der Pi genau während des Netzladens aus, bleibt Netzladen am Wechselrichter an. Ob er dann bis zur Reserve weiter aus dem Netz nachlädt, klärt noch ein kurzer Test."]},
        {"title": "Notfall-Boden", "items": [
            f"Fällt der Akku unter {c['floor_pct']} %, lädt der Pi ihn kurz aus dem Netz auf {c['floor_target_pct']} %. Das schützt die Zellen vor Tiefentladung.",
            "Das kostet höchstens ein paar Cent. Fällt der Pi aus, greift nur noch die Abschaltung bei 10 %."]},
        {"title": "Schutzregeln für das Schreiben", "items": [
            "Der Pi schreibt nur diese Register: Reserve der 6 Zeitfenster (166–171), Netz-Haken (172–177) und Netzladen (130). Alles andere ist im Programm gesperrt.",
            f"Reserve nur zwischen {c['min_pct']} und {c['max_pct']} %.",
            f"Nur bei einer Änderung, höchstens {c['max_writes_day']} Schreibvorgänge am Tag (schont den Speicher im Wechselrichter).",
            "Nach jedem Schreiben wird zurückgelesen. Stimmt etwas nicht, gibt es eine Meldung und keinen zweiten Versuch.",
            f"Ist die berechnete Reserve älter als {c['stale_min']} Minuten, nimmt der Sammler die Monatsreserve und beendet ein laufendes Netzladen.",
            "Kein Fernsteuermodus (Register 1100) und nie die Register 80, 81, 91–94."]},
    ]
