"""Heizungs-Kachel (Viessmann ueber Home Assistant / ViCare) und Hinweis-Zeile ("Waschmaschine heute am besten ...").

/api/heat   Live-Werte aus HA (60 s zwischengespeichert), Gas je Tag der letzten 7 Tage aus dem HA-Verlauf
            (HA behaelt 10 Tage; der Sammler legt die Werte zusaetzlich dauerhaft in VictoriaMetrics ab).
/api/hints  kurze Tipps aus PV-Prognose und Verbrauchsprofil (Heute-Plan).
"""
import os
import re
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import requests
import yaml
from fastapi import APIRouter

router = APIRouter(prefix="/api")
HA_URL = os.environ.get("HA_URL", "http://host.docker.internal:8123")
TZ_NAME = "Europe/Berlin"
_cache = {"heat": (0, None), "hints": (0, None)}

MODE_DE = {"heat": "Heizen", "auto": "Automatik", "off": "Aus", "heat_cool": "Heizen", "standby": "Standby",
           "dhw": "Nur Warmwasser", "dhwandheating": "Heizen + Warmwasser", "forcedreduced": "Reduziert",
           "forcednormal": "Dauernd Normal", "comfort": "Komfort", "eco": "Eco", "reduced": "Reduziert",
           "normal": "Normal", "none": "Normal", "heating": "Heizen", "away": "Abwesend", "home": "Zuhause",
           "performance": "Leistung", "on": "An"}


@lru_cache
def hcfg():
    return (yaml.safe_load(open("config/app.yaml")) or {}).get("heating") or {}


def _ha(path, **params):
    tok = os.environ.get("HA_TOKEN", "")
    if not tok:
        raise RuntimeError("no_token")
    r = requests.get(f"{HA_URL}{path}", params=params, timeout=6, headers={"Authorization": f"Bearer {tok}"})
    r.raise_for_status()
    return r.json()


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _match(states, pat):
    rx = [re.compile(p) for p in (pat if isinstance(pat, list) else [pat])]
    return [s for s in states if any(r.search(s["entity_id"]) for r in rx)]


NA = ("unavailable", "unknown", "none", "null", "")


def _mode(v):
    """Betriebsart auf Deutsch; Rohzustaende aus HA (unavailable/unknown) gibt es nicht als Text, sondern als None."""
    if v is None or str(v).strip().lower() in NA:
        return None
    return MODE_DE.get(str(v).lower(), v)


def _daily7(entities):
    """Wert je Tag (letzte 7 Tage inkl. heute) aus dem HA-Verlauf: Tagesmaximum der "heute"-Zaehler, mehrere addiert
    (Gas = Heizen + Warmwasser)."""
    ck = "d7:" + ",".join(entities)
    t, d = _cache.get(ck, (0, None))
    if d is not None and time.time() - t < 600:
        return d
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(TZ_NAME)
    today = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=6)
    utc = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")   # HA will UTC mit Z
    hist = _ha(f"/api/history/period/{utc(start)}", filter_entity_id=",".join(entities),
               minimal_response="1", no_attributes="1", end_time=utc(datetime.now(tz)))
    days = [(start + timedelta(days=i)).date() for i in range(7)]
    tot = {k: 0.0 for k in days}
    seen = {k: False for k in days}
    for series in hist:
        mx = {}
        for p in series:
            v = _num(p.get("state"))
            ts = p.get("last_changed") or p.get("lu")
            if v is None or ts is None:
                continue
            dt = (datetime.fromtimestamp(ts, tz) if isinstance(ts, (int, float))
                  else datetime.fromisoformat(ts).astimezone(tz))
            # Der "heute"-Zaehler springt um Mitternacht auf 0; Werte in den ersten Minuten nach 0 Uhr koennen noch
            # vom Vortag stammen (Cloud-Verzug) -> erst ab 00:15 dem neuen Tag zuordnen
            day = (dt - timedelta(minutes=15)).date()
            if day in mx:
                mx[day] = max(mx[day], v)
            else:
                mx[day] = v
        for k, v in mx.items():
            if k in tot:
                tot[k] += v
                seen[k] = True
    d = [{"day": k.isoformat(), "v": round(tot[k], 2) if seen[k] else None} for k in days]
    _cache[ck] = (time.time(), d)
    return d


def _is_err(s):
    """0 / 0.0 / ok / kein Fehler = kein Fehler (HA liefert Zahlencodes als '0.0')."""
    st = str(s.get("state", "")).strip().lower()
    if s["entity_id"].startswith("binary_sensor."):
        return st == "on"
    try:
        return float(st) != 0
    except ValueError:
        return st not in ("", "0", "ok", "kein fehler", "no error", "normal", "none")


_CODES = None


def _code_text(hx):
    global _CODES
    if _CODES is None:
        try:
            with open("/app/config/vicare-codes.yaml", encoding="utf-8") as f:
                _CODES = {str(k).upper(): v for k, v in (yaml.safe_load(f) or {}).items()}
        except Exception:
            _CODES = {}
    return _CODES.get(hx.upper(), "Bedeutung nicht hinterlegt, im Display bzw. ViCare-App nachsehen")


@router.get("/heat")
def heat():
    t, d = _cache["heat"]
    if d is not None and time.time() - t < 60:
        return d
    c = hcfg()
    try:
        states = _ha("/api/states")
    except RuntimeError:
        return {"status": "no_token"}
    except Exception as e:
        return {"status": "ha_error", "error": str(e)[:120]}
    ents = c.get("entities") or {}
    out = {"status": "ok", "values": {}, "units": {}, "updated": None}
    avail = 0
    for key, pat in ents.items():
        ss = _match(states, pat)
        if not ss:
            continue
        av = [s for s in ss if s.get("state") not in ("unavailable", "unknown")]
        avail += len(av)
        if key == "error":
            # sensor.*burner_error_code ist unsere eigene MQTT-Weiterleitung des Brennercodes (kommt unten direkt aus VM)
            out["errors"] = [{"name": s["attributes"].get("friendly_name", s["entity_id"]), "state": s["state"]}
                             for s in av if "burner_error_code" not in s["entity_id"] and _is_err(s)]
            continue
        vals = [v for v in (_num(s["state"]) if s["state"] not in ("on", "off") else float(s["state"] == "on")
                            for s in av) if v is not None]
        if not vals:
            continue
        out["values"][key] = round(sum(vals), 2) if key.endswith("_today") else vals[0]
        out["units"][key] = ss[0]["attributes"].get("unit_of_measurement")
        for s in av:
            out["updated"] = max(out["updated"] or "", s.get("last_updated", ""))
    cl = _match(states, c.get("climate", r"climate\..*"))
    if cl:
        a = cl[0]["attributes"]
        out["climate"] = {"mode": _mode(a.get("active_vicare_mode") or cl[0]["state"]),
                          "preset": _mode(a.get("active_vicare_program") or a.get("preset_mode")),
                          "target": a.get("temperature"), "current": a.get("current_temperature"),
                          "action": a.get("hvac_action"), "name": a.get("friendly_name")}
        cl_ok = cl[0]["state"] not in ("unavailable", "unknown")
        avail += cl_ok
        if not cl_ok:   # Heizkreis gerade nicht abrufbar (ViCare-Cloud): Kachel sagt das auf Deutsch
            out["climate_na"] = True
    wh = _match(states, c.get("water_heater", r"water_heater\..*"))
    if wh:
        a = wh[0]["attributes"]
        out["dhw"] = {"mode": _mode(wh[0]["state"]), "target": a.get("temperature") or out["values"].get("dhw_target"),
                      "current": a.get("current_temperature")}
    if not (ents and (out["values"] or "climate" in out)):
        out["status"] = "no_entities" if avail == 0 and not any(_match(states, p) for p in ents.values()) else "offline"
    elif avail == 0:
        out["status"] = "offline"
    try:   # Fehlercode des Brenners (Sammler liest ihn alle 5 min aus der ViCare-Diagnose)
        import energy
        ec = energy.one("last_over_time(vicare_burner_error_code[20m])")
        out["error_code"] = ec
        if ec is not None and ec != 0:
            hx = format(int(ec), "02X") if ec > 0 else "?"
            out["error_text"] = _code_text(hx)
            out.setdefault("errors", []).append({"name": "Brenner-Fehlercode", "state": f"{hx} – {out['error_text']}"})
    except Exception:
        pass
    p = out["values"].get("pressure")
    out["pressure_limits"] = {"warn": c.get("pressure_warn_bar", 1.2), "alarm": c.get("pressure_alarm_bar", 0.8),
                              "target": c.get("pressure_target_bar", 1.8), "high": c.get("pressure_high_bar", 2.5)}
    out["pressure_state"] = (None if p is None or p <= 0 else "rot" if p < out["pressure_limits"]["alarm"]
                             else "gelb" if p < out["pressure_limits"]["warn"] or p > out["pressure_limits"]["high"]
                             else "ok")
    gas_ids = [s["entity_id"] for s in _match(states, ents.get("gas_today", "$^"))]
    try:
        out["gas7"] = _daily7(gas_ids) if gas_ids else None
    except Exception:
        out["gas7"] = None
    pw_ids = [s["entity_id"] for s in _match(states, ents.get("power_today", "$^"))]
    try:
        p7 = _daily7(pw_ids) if pw_ids else None
        out["power_yesterday"] = p7[-2]["v"] if p7 and len(p7) > 1 else None
    except Exception:
        out["power_yesterday"] = None
    u = (out["units"].get("gas_today") or "").replace("³", "3").lower()
    out["gas_kwh_factor"] = c.get("gas_kwh_per_m3", 10.3) if "m3" in u else 1.0
    _cache["heat"] = (time.time(), out)
    return out


# ------------------------------------------------------------------ Hinweis-Zeile
def _best_window(series, now, hours, need_kw):
    """Bestes zusammenhaengendes Fenster (hours) heute ab jetzt mit dem groessten PV-Ueberschuss ueber dem Grundverbrauch."""
    n = int(hours * 4)
    s = [x for x in series if x["t"] >= now - 900]
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(TZ_NAME)
    today = datetime.now(tz).date()
    s = [x for x in s if datetime.fromtimestamp(x["t"], tz).date() == today]
    best = None
    for i in range(0, max(0, len(s) - n + 1)):
        w = s[i:i + n]
        surplus = sum(max(0.0, x["pv"] - x["load"]) for x in w)          # kWh je Viertelstunde
        share = min(1.0, surplus / (need_kw * hours)) if need_kw else 0
        if best is None or surplus > best[0]:
            best = (surplus, share, w[0]["t"], w[-1]["t"] + 900)
    return best


@router.get("/hints")
def hints():
    t, d = _cache["hints"]
    if d is not None and time.time() - t < 900:
        return d
    import plan
    out = []
    try:
        p = plan.today()
    except Exception:
        p = None
    if p and p.get("series"):
        now = time.time()
        hm = lambda ts: datetime.fromtimestamp(ts).strftime("%H:%M")
        b = _best_window(p["series"], now, 2, 1.0)   # Waschmaschine: ca. 2 h, im Mittel ~1 kW
        if b and b[1] >= 0.5:
            out.append({"icon": "🧺", "text": f"Waschmaschine/Spülmaschine heute am besten {hm(b[2])}–{hm(b[3])} Uhr "
                                             f"(Sonne deckt ca. {b[1] * 100:.0f} %)."})
        elif b and b[1] >= 0.2:
            out.append({"icon": "🧺", "text": f"Heute wenig Sonne: Waschmaschine am ehesten {hm(b[2])}–{hm(b[3])} Uhr "
                                             f"(Sonne deckt ca. {b[1] * 100:.0f} %)."})
        else:
            tom = (p.get("pv") or {}).get("tomorrow_kwh")
            peak = (p.get("pv") or {}).get("tomorrow_peak")
            if tom and tom >= 8 and peak:
                out.append({"icon": "🧺", "text": f"Heute kaum Sonne. Große Wäsche lieber morgen um {hm(peak)} Uhr "
                                                 f"({tom:.0f} kWh Sonne erwartet)."})
            else:
                out.append({"icon": "🧺", "text": "Heute und morgen kaum Sonne: Waschzeit egal, Strom kommt aus Akku/Netz "
                                                 "(Festpreis)."})
    d = {"hints": out}
    _cache["hints"] = (time.time(), d)
    return d
