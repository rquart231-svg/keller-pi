"""Web-App "Keller": Live-Daten, Kennzahlen, Verlauf und Schalten.

Datenquelle: MariaDB (Tabellen latest und measurements, gefuellt vom Sammler).
Beschreibung der Werte (Gruppen, Texte, Einheiten): config/deye_registers.yaml.
Schalten: ueber die Home-Assistant-API (HA ist die Geraeteschicht).
"""
import os
import time
from functools import lru_cache

import pymysql
import requests
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

import bericht
import camera
import control
import datencheck
import energy
import factsx
import netzplus
import fakten
import heat
import keller
import pistatus
import ereignisse
import grid
import plan
import waste

app = FastAPI(title="Keller")


@app.middleware("http")
async def no_stale_html(request, call_next):
    """Startseite nie aus dem Browser-Cache (iPhone/HA-App zeigten sonst alte Versionen); JS/CSS kommen per ?v= frisch."""
    resp = await call_next(request)
    if request.url.path in ("/", "/index.html"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


app.include_router(energy.router)
app.include_router(waste.router)
app.include_router(plan.router)
app.include_router(heat.router)
app.include_router(control.router)
app.include_router(camera.router)
app.include_router(pistatus.router)
app.include_router(grid.router)
app.include_router(factsx.router)
app.include_router(netzplus.router)
app.include_router(fakten.router)
app.include_router(keller.router)
app.include_router(datencheck.router)
app.include_router(bericht.router)
datencheck.start()
bericht.start()
HA_URL = os.environ.get("HA_URL", "http://host.docker.internal:8123")
HA_HEADERS = {"Authorization": f"Bearer {os.environ.get('HA_TOKEN', '')}"}
SOURCE = "deye"


def db():
    return pymysql.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        user=os.environ["MARIADB_USER"], password=os.environ["MARIADB_PASSWORD"],
        database=os.environ["MARIADB_DATABASE"], cursorclass=pymysql.cursors.DictCursor,
    )


@lru_cache
def regmap():
    return yaml.safe_load(open("config/deye_registers.yaml"))


@lru_cache
def appcfg():
    return yaml.safe_load(open("config/app.yaml"))


def latest_values():
    with db() as c, c.cursor() as cur:
        cur.execute("SELECT metric, value, ts FROM latest WHERE source=%s", (SOURCE,))
        return {r["metric"]: r for r in cur.fetchall()}


@app.get("/api/schema")
def schema():
    """Gruppen und Werte mit Texten fuer die Detail-Reiter."""
    rm = regmap()
    groups = [{k: g.get(k) for k in ("id", "title", "icon", "intro", "interval")} |
              {"items": [{k: i.get(k) for k in ("key", "label", "unit", "help", "lookup", "format")} for i in g["items"]]}
              | {"extra": bool(g.get("extra"))}
              for g in rm["groups"] + (rm.get("derived_groups") or []) + (rm.get("extra_groups") or [])]
    m = rm.get("modules") or {}
    modules = None
    if m.get("enabled"):
        modules = {"count": m["count"], "title": m.get("title"), "icon": m.get("icon"), "intro": m.get("intro"),
                   "items": [{k: i.get(k) for k in ("key", "label", "unit", "help")} for i in m["items"]]}
    return {"groups": groups, "modules": modules}


@app.get("/api/config")
def config():
    """Tarif, Einspeiseverguetung und Anlagendaten fuer die Anzeige."""
    c = appcfg()
    tariff = c.get("tariff")
    if tariff and tariff.get("dynamic"):
        tariff = {**tariff, "dynamic": energy.dyn_config()}
    return {"tariff": tariff, "feed_in": c.get("feed_in"), "plant": c.get("plant"),
            "battery": c.get("battery")}


@app.get("/api/latest")
def latest():
    return {k: {"v": r["value"], "ts": r["ts"].isoformat()} for k, r in latest_values().items()}


_SUM = {"t": 0, "res": None}


@app.get("/api/summary")
def summary():
    """Mehrere Bildschirme (TV, Handy, PC) teilen sich ein Ergebnis fuer 3 s."""
    if _SUM["res"] is None or time.time() - _SUM["t"] > 3:
        _SUM.update(res=_summary(), t=time.time())
    return _SUM["res"]


def _summary():
    """Fuer Menschen wichtige Kennzahlen und Warnungen."""
    L = {k: r["value"] for k, r in latest_values().items()}
    g = L.get
    cfg = appcfg()
    out = {}
    pv = sum(g(k, 0) for k in ("pv1_power", "pv2_power"))
    gridside = None
    if g("grid_power") is not None and g("internal_power") is not None:
        gridside = max(0, g("grid_power") - g("internal_power"))   # Verbraucher zwischen Zaehler und WR
    out["flow"] = {"pv": pv, "load": g("load_power"), "grid": g("grid_power"),
                   "battery": g("battery_power"), "soc": g("battery_soc"),
                   "pv1": g("pv1_power"), "pv2": g("pv2_power"),
                   "ups": g("ups_power"), "gridside": gridside, "inverter": g("inverter_power"),
                   "loss": g("inverter_loss_power"), "freq": g("grid_frequency"),
                   "temp_dc": g("temp_dc"), "temp_ac": g("temp_ac"), "temp_bat": g("battery_temp"),
                   "state": g("device_state"),
                   # Hausverbrauch je Phase: alle Hauskreise hängen am LOAD-Ausgang (Nutzer 08.12.)
                   "ph1": g("ups_l1_power"), "ph2": g("ups_l2_power"), "ph3": g("ups_l3_power"),
                   "v1": g("load_l1_voltage"), "v2": g("load_l2_voltage"), "v3": g("load_l3_voltage")}
    # Autarkie = Anteil des Verbrauchs, der NICHT aus dem Netz kam; Eigenverbrauch = Anteil PV, der nicht eingespeist wurde
    load_t, imp_t, pv_t, exp_t = (g(k) or 0 for k in ("load_energy_today", "import_today", "pv_energy_today", "export_today"))
    out["autarky_today"] = round(100 * max(0, 1 - imp_t / load_t), 0) if load_t else None
    out["self_use_today"] = round(100 * max(0, 1 - exp_t / pv_t), 0) if pv_t else None
    out["today"] = {k: g(k) for k in ("pv_energy_today", "load_energy_today", "import_today", "export_today",
                                      "bat_charge_today", "bat_discharge_today", "inverter_loss_today")}
    out["inverter_loss_power"] = g("inverter_loss_power")
    out["money_today"] = energy.money({k: v or 0 for k, v in out["today"].items()})
    # Akku-Restzeit bzw. Zeit bis voll
    cap, min_soc = cfg["battery"]["capacity_kwh"], cfg["battery"]["min_soc"]
    soc, bp = g("battery_soc"), g("battery_power")
    out["battery_eta"] = None
    if soc is not None and bp is not None:
        if bp > 50:
            kwh = max(0, soc - min_soc) / 100 * cap
            out["battery_eta"] = {"mode": "leer", "hours": round(kwh * 1000 / bp, 1)}
        elif bp < -50:
            kwh = (100 - soc) / 100 * cap
            out["battery_eta"] = {"mode": "voll", "hours": round(kwh * 1000 / -bp, 1)}
        else:
            out["battery_eta"] = {"mode": "ruhe"}
    out["battery_kwh"] = round(soc / 100 * cap, 1) if soc is not None else None
    try:
        out["money_outlook"] = energy.money_outlook({k: v or 0 for k, v in out["today"].items()}, soc, cap, min_soc)
    except Exception:
        out["money_outlook"] = None
    # Meldungen in drei Stufen: rot = Handeln nötig, gelb = beobachten, info = Hinweis. Jede mit "todo".
    w, warn = [], cfg["warn"]
    oev = open_events()
    for e in oev:
        x = {"level": e["level"], "text": e["text"], "todo": e["todo"], "since": e["started"].isoformat(), "key": None,
             "source": e["source"], "code": e["code"]}
        if e["code"] == "grid:down":   # Stromausfall: Restlaufzeit live statt Stand beim Beginn
            x["key"] = "grid_down"
            off_min = cfg["battery"].get("offgrid_min_soc", 20)
            if soc is not None:
                kwh = max(0, soc - off_min) / 100 * cap
                ld = max(g("load_power") or 0, 50)
                x["text"] = f"Stromausfall! Haus läuft auf Akku: {soc:.0f} %, {kwh:.1f} kWh nutzbar".replace(".", ",")
                x["outage"] = {"soc": soc, "kwh": round(kwh, 1), "load_w": round(ld), "hours": round(kwh * 1000 / ld, 1),
                               "hours_at_300": round(kwh * 1000 / 300, 1)}
        w.append(x)
    if g("device_state") in (3, 4) and not any(x.get("source") == "deye" for x in w):
        w.append({"level": "rot" if g("device_state") == 4 else "gelb", "key": "device_state",
                  "text": "Wechselrichter meldet " + ("Fehler" if g("device_state") == 4 else "Warnung"),
                  "todo": "Display am Wechselrichter ansehen und Code notieren."})
    if g("battery_temp") is not None:
        if g("battery_temp") >= warn["temp_battery_c"]:
            w.append({"level": "gelb", "text": f"Akku warm: {g('battery_temp'):.0f} °C", "key": "battery_temp",
                      "todo": "Raumtemperatur prüfen. Über 50 °C drosselt der Akku."})
        elif g("battery_temp") <= warn.get("temp_battery_min_c", 5):
            w.append({"level": "gelb", "text": f"Akku kalt: {g('battery_temp'):.0f} °C", "key": "battery_temp",
                      "todo": "Unter 5 °C lädt der Akku nur langsam oder gar nicht. Keller frostfrei halten."})
    for ph in (1, 2, 3):
        v = g(f"grid_l{ph}_voltage")
        if v and not warn["grid_voltage_min"] <= v <= warn["grid_voltage_max"]:
            w.append({"level": "gelb", "text": f"Netzspannung L{ph} ungewöhnlich: {v:.0f} V", "key": f"grid_l{ph}_voltage",
                      "todo": "Meist kurzzeitig. Bleibt es, Netzbetreiber informieren."})
    if soc is not None and soc <= min_soc + 2 and (bp or 0) >= 0:
        w.append({"level": "info", "text": f"Akku fast leer ({soc:.0f} %)", "key": "battery_soc",
                  "todo": "Nichts zu tun: der Wechselrichter schaltet auf Netzbezug um."})
    exp_ah = cfg["battery"].get("expected_ah")
    if exp_ah and g("x_settings_battery_capacity") and abs(g("x_settings_battery_capacity") - exp_ah) > 5:
        w.append({"level": "gelb", "key": "x_settings_battery_capacity",
                  "text": f"Akkukapazität im Wechselrichter: {g('x_settings_battery_capacity'):.0f} Ah, erwartet {exp_ah} Ah",
                  "todo": "Am Display unter Batterie-Einstellungen 'Batt Capacity' prüfen (mit Installateur/Handbuch)."})
    for n in range(1, 21):
        hi, lo = g(f"module{n}_cell_v_max"), g(f"module{n}_cell_v_min")
        if hi and lo and hi - lo >= warn["cell_imbalance_v"]:
            w.append({"level": "gelb", "text": f"Akkumodul {n}: Zellen ungleich ({(hi-lo)*1000:.0f} mV)",
                      "key": f"module{n}_cell_v_max", "todo": "Akku einmal voll laden lassen (Ausgleich)."})
    ages = [r["ts"] for r in latest_values().values()]
    if ages:
        from datetime import datetime
        age = (datetime.now() - max(ages)).total_seconds()
        if age > 120:
            w.append({"level": "rot", "text": f"Keine neuen Daten seit {int(age // 60)} Minuten", "key": None,
                      "todo": "RS485-Kabel am Wechselrichter und Pi prüfen, ggf. Pi neu starten."})
    # Besondere Ereignisse: Pi-Zustand und Keller (Lüfter, Pumpe, Wasser); siehe web/ereignisse.py
    try:
        w += ereignisse.pi_warnings(warn)
    except Exception:
        pass
    try:
        with db() as c, c.cursor() as cur:
            kw, out["states"] = ereignisse.keller(cur, oev)
        w += kw
    except Exception:
        out["states"] = []
    order = {"rot": 0, "gelb": 1, "info": 2}
    w.sort(key=lambda x: order.get(x["level"], 3))
    out["warnings"] = w
    return out


def open_events():
    with db() as c, c.cursor() as cur:
        cur.execute("SELECT source, code, level, text, todo, started FROM events WHERE ended IS NULL "
                    "ORDER BY started DESC")
        return cur.fetchall()


@app.get("/api/events")
def events(limit: int = 200):
    """Ereignis-Historie (neueste zuerst)."""
    with db() as c, c.cursor() as cur:
        cur.execute("SELECT source, code, level, text, todo, started, ended FROM events "
                    "ORDER BY started DESC LIMIT %s", (min(limit, 1000),))
        return [{**r, "started": r["started"].isoformat(), "ended": r["ended"] and r["ended"].isoformat()}
                for r in cur.fetchall()]


@app.get("/api/history")
def history(metric: str, hours: int = 24, points: int = 300):
    """Verlauf, auf hoechstens `points` Punkte gemittelt."""
    hours = max(1, min(hours, 24 * 90))
    bucket = max(60, hours * 3600 // points)
    with db() as c, c.cursor() as cur:
        cur.execute("""SELECT FROM_UNIXTIME(FLOOR(UNIX_TIMESTAMP(ts)/%s)*%s) t, AVG(value) v
                       FROM measurements WHERE source=%s AND metric=%s AND ts > NOW() - INTERVAL %s HOUR
                       GROUP BY t ORDER BY t""", (bucket, bucket, SOURCE, metric, hours))
        return [{"t": r["t"].isoformat(), "v": r["v"]} for r in cur.fetchall()]


@app.get("/api/devices")
def devices():
    """Schaltbare Geraete aus Home Assistant (Licht, Schalter)."""
    if not os.environ.get("HA_TOKEN"):
        return []
    r = requests.get(f"{HA_URL}/api/states", headers=HA_HEADERS, timeout=5)
    r.raise_for_status()
    return [{"entity_id": s["entity_id"], "state": s["state"],
             "name": s["attributes"].get("friendly_name", s["entity_id"])}
            for s in r.json() if s["entity_id"].split(".")[0] in ("light", "switch")]


@app.post("/api/devices/{entity_id}/toggle")
def toggle(entity_id: str):
    domain = entity_id.split(".")[0]
    if domain not in ("light", "switch"):
        raise HTTPException(400, "Nur Licht und Schalter")
    r = requests.post(f"{HA_URL}/api/services/{domain}/toggle", headers=HA_HEADERS,
                      json={"entity_id": entity_id}, timeout=5)
    r.raise_for_status()
    return {"ok": True}


app.mount("/", StaticFiles(directory="static", html=True), name="static")
