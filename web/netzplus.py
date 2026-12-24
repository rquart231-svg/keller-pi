"""Energie-Seite, Ausbau 21.12.: Frequenz-Sprung zur vollen Stunde, Prognose gegen Wirklichkeit, Pumpspeicher,
LNG-Terminals, Ereignisse der letzten 24 h. Alles leicht: eigene Messwerte aus VictoriaMetrics, wenige externe Abrufe
(Energy-Charts 4x je Stunde, GIE ALSI 4x am Tag), Ergebnisse zwischengespeichert, Ausfaelle ueber guarded()."""
import json
import os
import time
from datetime import datetime, timedelta

import requests
from fastapi import APIRouter

from energy import TZ, vm_range
from factsx import SRC, guarded

router = APIRouter(prefix="/api/grid")
DATA = os.environ.get("NETZPLUS_DIR", "/app/data")
EC_FC = "https://api.energy-charts.info/public_power_forecast"
ALSI = "https://alsi.gie.eu/api"
FCR_MW_PER_MHZ = 15          # ENTSO-E-Richtwert Kontinentaleuropa: 3000 MW Regelleistung bei 200 mHz
PUMP_GWH = 40                # Speicherinhalt aller deutschen Pumpspeicher, gerundet (Fraunhofer ISE / BNetzA, ca.)
ETA = 0.87                   # Wirkungsgrad je Richtung (Rundlauf ~75 %)


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


# --------------------------------------------------------------------------- 1 Stundensprung
_JUMP = {}                   # Stunde (unix) -> Ergebnis, abgeschlossene Stunden bleiben im Speicher


def _jump(h):
    """Frequenz am Haus um eine volle Stunde: Grundlinie 5..1 min davor, groesster Ausschlag -30 s..+2 min,
    Zeit bis zur Beruhigung. Messung alle ~2 s (Deye)."""
    r = vm_range("deye_grid_frequency", h - 300, h + 240, 2)
    pts = [(float(t), float(v)) for t, v in (r[0]["values"] if r else [])]
    if len(pts) < 60:
        return None
    base = _mean([v for t, v in pts if t < h - 60])
    win = [(t, v) for t, v in pts if h - 30 <= t <= h + 120]
    post = _mean([v for t, v in pts if t >= h + 180])
    if base is None or not win or post is None:
        return None
    tx, vx = max(win, key=lambda p: abs(p[1] - base))
    rec = None
    calm = max(0.008, abs(post - 50) + 0.004)
    for t, v in pts:
        if t > tx and abs(v - 50) <= calm:
            rec = round(t - tx)
            break
    d50 = round((vx - 50) * 1000)
    return {"hour": int(h), "base_hz": round(base, 3), "peak_hz": round(vx, 3), "peak_t": int(tx),
            "jump_mhz": round((vx - base) * 1000), "dev50_mhz": d50, "recovery_s": rec,
            "fcr_mw": abs(d50) * FCR_MW_PER_MHZ if abs(d50) > 10 else 0}


@router.get("/hourjump")
def hourjump():
    """Stundenspruenge der letzten 24 h (Frequenz am Hausanschluss)."""
    now = time.time()
    h_last = int(now // 3600 * 3600)
    if now - h_last < 250:
        h_last -= 3600            # laufende Stunde erst nach 4 min auswerten
    out = []
    for h in range(h_last - 23 * 3600, h_last + 1, 3600):
        if h not in _JUMP:
            try:
                r = _jump(h)
            except Exception:
                continue          # VM kurz weg: naechstes Mal
            if r is not None or now - h > 3 * 3600:
                _JUMP[h] = r      # Luecke frischer Stunden nicht dauerhaft merken
        if _JUMP.get(h):
            out.append(_JUMP[h])
    for k in [k for k in _JUMP if k < h_last - 30 * 3600]:
        del _JUMP[k]
    big = max(out, key=lambda x: abs(x["dev50_mhz"])) if out else None
    return {"hours": out, "biggest": big, "fcr_note": f"Richtwert ENTSO-E: etwa {FCR_MW_PER_MHZ} MW Regelleistung je mHz"}


# --------------------------------------------------------------------------- 2 Prognose gegen Wirklichkeit
_FC = {"t": 0, "res": None, "ttl": 3600}
FC_TYPES = [("solar", "Solar", "energy_charts_power_solar"), ("wind_onshore", "Wind an Land", "energy_charts_power_wind_onshore"),
            ("wind_offshore", "Wind auf See", "energy_charts_power_wind_offshore"), ("load", "Verbrauch", "energy_charts_power_load")]


def _fc_file(day):
    return os.path.join(DATA, f"prognose_{day}.json")


def _fc_load(day):
    """Day-Ahead-Prognose eines Tages; einmal geladen wird sie als Datei gemerkt (bleibt fuer den Vergleich gestern)."""
    try:
        with open(_fc_file(day)) as fh:
            return json.load(fh)
    except Exception:
        pass
    res = {}
    for pt, _, _ in FC_TYPES:
        r = requests.get(EC_FC, timeout=30, params={"country": "de", "production_type": pt, "forecast_type": "day-ahead"})
        r.raise_for_status()
        j = r.json()
        res[pt] = [[int(t), v] for t, v in zip(j.get("unix_seconds") or [], j.get("forecast_values") or []) if v is not None]
        time.sleep(2)             # Energy-Charts bremst schnelle Folgeabrufe
    if not res.get("solar") or datetime.fromtimestamp(res["solar"][0][0], TZ).date().isoformat() != day:
        raise ValueError("Prognose nicht fuer heute")
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(_fc_file(day) + ".tmp", "w") as fh:
            json.dump(res, fh)
        os.replace(_fc_file(day) + ".tmp", _fc_file(day))
        for f in os.listdir(DATA):          # nur 8 Tage aufheben
            if f.startswith("prognose_") and f < f"prognose_{(datetime.now(TZ).date() - timedelta(days=8)).isoformat()}":
                os.remove(os.path.join(DATA, f))
    except OSError:
        pass
    return res


def _fc_day(day, d0, fc):
    """Vergleich je Stunde: Prognose und gemessene Werte (VM, Energy-Charts public_power) in MW."""
    out = {}
    end = min(time.time(), d0 + 86400)
    for pt, name, metric in FC_TYPES:
        r = vm_range(f"avg_over_time({metric}[1h])", d0 + 3599, end + 3599, 3600)
        act = {int(float(t)) - 3599: float(v) for t, v in (r[0]["values"] if r else [])}
        hrs = {}
        for t, v in fc.get(pt, []):
            if not d0 <= t < d0 + 86400:
                continue
            hrs.setdefault(t // 3600 * 3600, []).append(v)
        rows = [[h, round(_mean(v)), round(act[h]) if h in act else None] for h, v in sorted(hrs.items())]
        done = [x for x in rows if x[2] is not None]
        out[pt] = {"name": name, "hours": rows,
                   "fc_gwh": round(sum(x[1] for x in done) / 1000, 1), "act_gwh": round(sum(x[2] for x in done) / 1000, 1),
                   "max_miss_mw": max((x[2] - x[1] for x in done), key=abs, default=0), "h": len(done)}
    return out


@router.get("/forecast")
def forecast():
    """Seit 24.12.2026 zeigt die Energie-Seite das nicht mehr, nur noch zum Nachsehen."""
    return _forecast()


@guarded("Prognosen (Energy-Charts)", _FC)
def _forecast():
    if _FC["res"] and time.time() - _FC["t"] < _FC["ttl"]:
        return _FC["res"]
    if time.time() - _FC.get("fail_t", 0) < 900:      # nach Fehler (z. B. 429) 15 min Ruhe, auch ohne alten Stand
        raise RuntimeError("Pause nach Fehler")
    try:
        return _forecast_load()
    except Exception:
        _FC["fail_t"] = time.time()
        raise


def _forecast_load():
    today = datetime.now(TZ).date()
    d0 = datetime(today.year, today.month, today.day, tzinfo=TZ).timestamp()
    res = {"today": _fc_day(today.isoformat(), d0, _fc_load(today.isoformat())), "source": "Energy-Charts (Fraunhofer ISE): Day-Ahead-Prognose der Netzbetreiber, Messwerte"}
    y = (today - timedelta(days=1)).isoformat()
    if os.path.exists(_fc_file(y)):
        res["yesterday"] = _fc_day(y, d0 - 86400, _fc_load(y))
    _FC.update(t=time.time(), res=res)
    return res


# --------------------------------------------------------------------------- 4 Pumpspeicher
_PUMP = {"t": 0, "res": None}


@router.get("/pump")
def pump():
    """Pumpspeicher letzte 24 h (15 min): Turbinen- und Pumpleistung, daraus geschaetzte Aenderung des Inhalts."""
    if _PUMP["res"] and time.time() - _PUMP["t"] < 600:
        return _PUMP["res"]
    now = time.time() // 900 * 900
    tu = vm_range("avg_over_time(energy_charts_power_hydro_pumped_storage[15m])", now - 86400, now, 900)
    pu = vm_range("avg_over_time(energy_charts_power_hydro_pumped_storage_consumption[15m])", now - 86400, now, 900)
    T = {int(float(t)): float(v) for t, v in (tu[0]["values"] if tu else [])}
    P = {int(float(t)): abs(float(v)) for t, v in (pu[0]["values"] if pu else [])}
    ts = sorted(set(T) | set(P))
    if not ts:
        return {"error": "keine Pumpspeicher-Werte", "series": []}
    turb = sum(T.get(t, 0) for t in ts) / 4 / 1000            # GWh
    pumped = sum(P.get(t, 0) for t in ts) / 4 / 1000
    delta = pumped * ETA - turb / ETA                           # Aenderung des Inhalts in GWh (Schaetzung)
    res = {"series": [[t, round(T.get(t, 0)), round(P.get(t, 0))] for t in ts], "turb_gwh": round(turb, 1),
           "pump_gwh": round(pumped, 1), "delta_gwh": round(delta, 1), "cap_gwh": PUMP_GWH,
           "now_mw": round(T.get(ts[-1], 0) - P.get(ts[-1], 0)),
           "source": "Energy-Charts (Fraunhofer ISE), Pumpspeicher Erzeugung und Verbrauch; Inhalt geschätzt"}
    _PUMP.update(t=now, res=res)
    return res


# --------------------------------------------------------------------------- 5 LNG-Terminals
_LNG = {"t": 0, "res": None, "ttl": 6 * 3600}


def _num(x):
    if isinstance(x, dict):           # ALSI liefert Mengen teils als {"lng": .., "gas": ..} oder mit anderen Schluesseln
        x = x.get("lng", next((v for v in x.values() if _num(v) is not None), None))
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return None


@router.get("/lng")
def lng():
    if _LNG.get("nokey") and not os.environ.get("ALSI_API_KEY"):
        SRC.pop("LNG-Terminals (ALSI)", None)     # kein Ausfall, nur noch kein Schluessel: Waechter nicht alarmieren
        return {"nokey": True}
    res = _lng()
    return {**res, "nokey": True} if _LNG.get("nokey") and "latest" not in res else res


@guarded("LNG-Terminals (ALSI)", _LNG)
def _lng():
    """Deutsche LNG-Terminals (GIE ALSI): Ausspeisung ins Netz GWh/Tag, Fuellstand der Tanks, 90 Tage Verlauf."""
    if _LNG["res"] and time.time() - _LNG["t"] < _LNG["ttl"]:
        return _LNG["res"]
    if time.time() - _LNG.get("fail_t", 0) < 900:
        raise RuntimeError("Pause nach Fehler")
    _LNG["fail_t"] = time.time()          # wird bei Erfolg unten zurueckgesetzt
    key = os.environ.get("ALSI_API_KEY") or os.environ.get("GIE_API_KEY", "")   # ALSI hat einen eigenen Schluessel
    frm = (datetime.now(TZ).date() - timedelta(days=95)).isoformat()
    r = requests.get(ALSI, timeout=30, headers={"x-key": key} if key else {},
                     params={"country": "de", "from": frm, "size": 120})
    if r.status_code in (401, 403) or "invalid or missing api key" in r.text[:300].lower():
        _LNG["nokey"] = True
        raise PermissionError("ALSI-Schluessel fehlt oder gilt nicht")
    r.raise_for_status()
    _LNG["nokey"] = False
    rows = r.json().get("data") or []
    pts = []
    for x in rows:
        so, inv, dtmi, dtrs = (_num(x.get(k)) for k in ("sendOut", "inventory", "dtmi", "dtrs"))
        inv = inv if inv is not None else _num(x.get("lngInventory"))
        if inv is not None and dtmi and inv > dtmi * 1.5:       # Einheiten passen nicht zusammen: kein Fuellstand
            inv = None
        if x.get("gasDayStart") and so is not None:
            pts.append((x["gasDayStart"], so, inv, dtmi, dtrs))
    pts.sort()
    if not pts:
        raise ValueError("ALSI ohne Daten")
    d, so, inv, dtmi, dtrs = pts[-1]
    res = {"latest": {"day": d, "sendout_gwh": round(so), "full_pct": round(100 * inv / dtmi, 1) if inv and dtmi else None,
                      "max_sendout_gwh": round(dtrs) if dtrs else None},
           "avg30_gwh": round(_mean([p[1] for p in pts[-30:]])), "series": [[p[0], round(p[1])] for p in pts[-90:]],
           "source": "GIE ALSI (Gas Infrastructure Europe), Terminals in Deutschland"}
    _LNG.update(t=time.time(), res=res, fail_t=0)
    return res


# --------------------------------------------------------------------------- 3 Ereignisse 24 h
_EV = {"t": 0, "res": None}


@router.get("/events")
def events():
    """Auffaellige Ereignisse der letzten 24 h, je mit Uhrzeit: grosse Stundenspruenge, Prognose-Abweichungen,
    tiefster/hoechster Boersenpreis, negative Preise. Nur aus bereits vorhandenen Werten.
    Seit 24.12.2026 zeigt die Energie-Seite das nicht mehr, nur noch zum Nachsehen."""
    if _EV["res"] and time.time() - _EV["t"] < 300:
        return _EV["res"]
    now = time.time()
    ev = []
    try:
        for j in hourjump()["hours"]:
            if abs(j["dev50_mhz"]) >= 40:
                ev.append({"t": j["hour"], "kind": "freq", "text": f"Frequenz-Sprung {'+' if j['dev50_mhz'] > 0 else '−'}{abs(j['dev50_mhz'])} mHz zum Stundenwechsel"})
    except Exception:
        pass
    try:
        fc = _FC["res"] or {}
        for part in ("yesterday", "today"):
            for pt, x in (fc.get(part) or {}).items():
                if pt == "load":
                    continue
                for h, f, a in x["hours"]:
                    if a is not None and now - 86400 <= h <= now and abs(a - f) >= 3000:
                        ev.append({"t": h, "kind": "fc", "text": f"{x['name']} {abs(a - f) / 1000:.1f} GW {'über' if a > f else 'unter'} Prognose".replace(".", ",")})
    except Exception:
        pass
    try:
        r = vm_range("energy_charts_price_day_ahead", now - 86400, now, 900)
        pr = [(float(t), float(v)) for t, v in (r[0]["values"] if r else [])]
        if pr:
            lo, hi = min(pr, key=lambda p: p[1]), max(pr, key=lambda p: p[1])
            ev.append({"t": lo[0], "kind": "price", "text": f"Börsenpreis am tiefsten: {lo[1]:.1f} ct/kWh".replace(".", ",")})
            ev.append({"t": hi[0], "kind": "price", "text": f"Börsenpreis am höchsten: {hi[1]:.1f} ct/kWh".replace(".", ",")})
            neg = [p for p in pr if p[1] < 0]
            if neg:
                ev.append({"t": neg[0][0], "kind": "neg", "text": f"Negative Preise: {len(neg) / 4:.1f} Stunden".replace(".", ",")})
    except Exception:
        pass
    ev = sorted((e for e in ev if e["t"] >= now - 86400), key=lambda e: e["t"])
    # gleiche Art dicht beieinander zusammenfassen (hoechstens 1 je Art und Stunde)
    seen, out = set(), []
    for e in ev:
        k = (e["kind"], int(e["t"] // 3600))
        if k not in seen:
            seen.add(k)
            out.append({**e, "t": int(e["t"])})
    res = {"from": int(now - 86400), "to": int(now), "events": out[-14:]}
    _EV.update(t=now, res=res)
    return res


# --------------------------------------------------------------------------- Netzqualitaet (eigene Messung)
_FQ = {"t": 0, "res": None}


@router.get("/freqstats")
def freqstats():
    """Netzfrequenz am Haus seit Mitternacht: Minuten ausserhalb +-50 / +-100 mHz, Extremwerte. Alle 10 min neu."""
    if _FQ["res"] and time.time() - _FQ["t"] < 600:
        return _FQ["res"]
    now = datetime.now(TZ)
    d0 = datetime(now.year, now.month, now.day, tzinfo=TZ).timestamp()
    r = vm_range("deye_grid_frequency", d0, now.timestamp(), 10)
    v = [(float(t), float(x)) for t, x in (r[0]["values"] if r else []) if 45 < float(x) < 55]
    if not v:
        return {"n": 0}
    o50 = sum(1 for _, x in v if abs(x - 50) > 0.05)
    o100 = sum(1 for _, x in v if abs(x - 50) > 0.1)
    lo, hi = min(v, key=lambda p: p[1]), max(v, key=lambda p: p[1])
    res = {"n": len(v), "minutes": round(len(v) / 6), "out50_min": round(o50 / 6), "out100_min": round(o100 / 6),
           "in50_pct": round(100 - 100 * o50 / len(v), 1), "min": [int(lo[0]), round(lo[1], 3)], "max": [int(hi[0]), round(hi[1], 3)],
           "mean": round(_mean([x for _, x in v]), 4)}
    _FQ.update(t=time.time(), res=res)
    return res


# --------------------------------------------------------------------------- 5 DWD-Wetterwarnungen
DWD_WARN = "https://www.dwd.de/DWD/warnungen/warnapp/json/warnings.json"
HOME_REGION = os.environ.get("HOME_WARN_REGION", "Barnim")
HOME_CELL = os.environ.get("HOME_WARN_CELL", "")          # optional: Warncell-ID des eigenen Kreises
# DWD-Warnstufen im JSON: 1 Vorabinformation, 2 Wetterwarnung (gelb), 3 markant (orange), 4 Unwetter (rot), 5 extrem (violett)
_WARN = {"t": 0, "res": None, "ttl": 600}


@router.get("/warn")
def warn():
    """Bei jedem Aufruf aus den zwischengespeicherten Rohwarnungen neu berechnet: abgelaufene Warnungen fallen
    auch dann weg, wenn der DWD gerade nicht erreichbar ist."""
    raw = _warn_raw()
    if raw.get("error"):
        return raw
    return {**_warn_sum(raw["list"], time.time()), "time": raw["time"], "home_region": HOME_REGION,
            "stale": bool(raw.get("stale")) or time.time() - _WARN["t"] > 3 * 3600,
            "source": "Deutscher Wetterdienst (DWD), amtliche Warnungen"}


def _warn_sum(lst, now):
    states, home, items = {}, [], {}
    for w in lst:
        if w["end"] is not None and w["end"] <= now:
            continue
        active = w["start"] <= now
        if not active and w["start"] > now + 12 * 3600:
            continue
        if active:
            states[w["st"]] = max(states.get(w["st"], 0), w["level"])
        it = items.setdefault((w["event"], w["level"]), {"event": w["event"], "level": w["level"], "states": set(),
                                                         "regions": set(), "active": False, "start": w["start"], "end": w["end"]})
        it["states"].add(w["st"])
        it["regions"].add(w["cell"])
        it["active"] = it["active"] or active
        it["start"] = min(it["start"], w["start"])
        it["end"] = None if (w["end"] is None or it["end"] is None) else max(it["end"], w["end"])
        if w["home"]:
            home.append({k: w[k] for k in ("event", "level", "headline", "start", "end", "region")} | {"active": active})
    lst2 = sorted(items.values(), key=lambda x: (-x["active"], -x["level"], -len(x["regions"])))[:8]
    for x in lst2:
        x["states"], x["regions"] = sorted(x["states"]), len(x["regions"])
    home.sort(key=lambda x: (-x["active"], -x["level"], x["start"]))
    return {"states": states, "items": lst2, "home": home[:4]}


@guarded("Wetterwarnungen (DWD)", _WARN)
def _warn_raw():
    """Amtliche Warnungen des Deutschen Wetterdienstes je Landkreis (ab Stufe Gelb), Abruf hoechstens alle 10 min."""
    if _WARN["res"] and time.time() - _WARN["t"] < _WARN["ttl"]:
        return _WARN["res"]
    if time.time() - _WARN.get("fail_t", 0) < 300:
        raise RuntimeError("Pause nach Fehler")
    _WARN["fail_t"] = time.time()
    r = requests.get(DWD_WARN, timeout=30)
    r.raise_for_status()
    txt = r.text.strip().lstrip("\ufeff")
    j = json.loads(txt if txt.startswith("{") else txt[txt.index("(") + 1:txt.rindex(")")])
    if not isinstance(j, dict) or "warnings" not in j:
        raise ValueError("DWD-Antwort ohne Warnungsliste")
    out = []
    for cid, cell in (j.get("warnings") or {}).items():
        for w in cell if isinstance(cell, list) else []:
            try:
                lv = int(w.get("level") or 0)
                st = w.get("stateShort")
                if not st or not 2 <= lv <= 5:          # Vorabinformation und unbekannte Stufen nicht einfaerben
                    continue
                start = (w.get("start") or 0) / 1000
                end = w["end"] / 1000 if w.get("end") else None
                reg = w.get("regionName") or ""
                hm = (cid == HOME_CELL) if HOME_CELL else HOME_REGION.lower() in reg.lower()
                out.append({"cell": cid, "st": st, "level": lv, "event": (w.get("event") or "Warnung").title(),
                            "headline": w.get("headline"), "start": int(start), "end": int(end) if end else None,
                            "region": reg, "home": hm})
            except (TypeError, ValueError, KeyError, AttributeError):
                continue
    res = {"time": int((j.get("time") or time.time() * 1000) / 1000), "list": out}
    _WARN.update(t=time.time(), res=res, fail_t=0)
    return res


# --------------------------------------------------------------------------- Wind je Netzgebiet (Regelzone)
# SMARD (Bundesnetzagentur) liefert Erzeugung je Regelzone. Installierte Leistung je Gebiet gibt es dort nicht als
# Schnittstelle: Wind an Land je Bundesland (MaStR-Auswertung, fakten.py wind_laender), die Laender grob ihrer
# Regelzone zugeordnet (Grenzen verlaufen teils quer durch NI/HE/BY -> Auslastung je Gebiet "ca.").
SMARD = "https://www.smard.de/app/chart_data"
WIND_LAND = {"BW": 2058, "BY": 2760, "BE": 17, "BB": 9525, "HB": 198, "HH": 121, "HE": 2792, "MV": 3931, "NI": 13976,
             "NW": 9074, "RP": 4327, "SL": 564, "SN": 1418, "ST": 5786, "SH": 9624, "TH": 1896}
ZONE = {"50Hertz": ["BE", "BB", "HH", "MV", "SN", "ST", "TH"], "TenneT": ["SH", "NI", "HB", "HE", "BY"],
        "Amprion": ["NW", "RP", "SL"], "TransnetBW": ["BW"]}
OFFSHORE = {"TenneT": 8987, "50Hertz": 1831}          # Nordsee / Ostsee, MW am 30.06.2026
WIND_2PCT_GW = 157                                    # UBA: 2 % der Landesflaeche reichen fuer 157 GW an Land
_RG = {"t": 0, "res": None, "ttl": 3600}
_RG_WEEK = {}                                         # abgeschlossene Wochendateien bleiben im Speicher
_RG_LOCK = __import__("threading").Lock()


def _smard_week(ses, f, zone, ts, final):
    key = (f, zone, ts)
    if key in _RG_WEEK:
        return _RG_WEEK[key]
    r = ses.get(f"{SMARD}/{f}/{zone}/{f}_{zone}_hour_{ts}.json", timeout=30)
    r.raise_for_status()
    s = {int(ms / 1000): v for ms, v in r.json().get("series", []) if v is not None}
    if final:
        _RG_WEEK[key] = s
    time.sleep(0.3)
    return s


def _zone(ses, zone, states, t0):
    ser = {}
    for f, k in ((4067, "on"), (1225, "off"), (4068, "pv")):
        if k == "off" and zone not in OFFSHORE:
            continue
        r = ses.get(f"{SMARD}/{f}/{zone}/index_hour.json", timeout=30)
        r.raise_for_status()
        idx = (r.json().get("timestamps") or [])[-3:]
        time.sleep(0.3)
        vals = {}
        for i, ts in enumerate(idx):
            vals.update(_smard_week(ses, f, zone, ts, final=i < len(idx) - 1))
        ser[k] = {t: v for t, v in vals.items() if t >= t0}
    hrs = sorted(ser["on"])
    if not hrs:
        raise ValueError(f"SMARD {zone}: keine Werte")
    off = ser.get("off", {})
    return {"states": states, "cap_on_mw": sum(WIND_LAND[s] for s in states), "cap_off_mw": OFFSHORE.get(zone, 0),
            "hours": [[t, round(ser["on"][t]), round(off[t]) if t in off else None,
                       round(ser["pv"][t]) if t in ser["pv"] else None] for t in hrs]}


@router.get("/regions")
def regions():
    if _RG["res"] and SRC.get("Wind je Netzgebiet (SMARD)", {}).get("ok") is not False and time.time() - _RG["t"] < _RG["ttl"]:
        return _RG["res"]
    if not _RG_LOCK.acquire(timeout=1):            # laeuft schon ein Abruf: alten Stand liefern, nicht warten
        return {**_RG["res"], "stale": True} if _RG["res"] else {"error": "wird geladen", "stale": True}
    try:
        return _regions()
    finally:
        _RG_LOCK.release()


@guarded("Wind je Netzgebiet (SMARD)", _RG)
def _regions():
    """Wind an Land, auf See und Solar je Regelzone, Stundenwerte der letzten 14 Tage (SMARD), mit Auslastung."""
    if _RG["res"] and time.time() - _RG["t"] < _RG["ttl"]:
        return _RG["res"]
    if time.time() - _RG.get("fail_t", 0) < 900:
        raise RuntimeError("Pause nach Fehler")
    _RG["fail_t"] = time.time()
    ses = requests.Session()
    ses.headers["User-Agent"] = "keller-pi/1.0"
    t0 = time.time() - 14 * 86400
    zones, bad = {}, []
    for k in [k for k in _RG_WEEK if k[2] / 1000 < t0 - 8 * 86400]:     # alte Wochen vergessen
        del _RG_WEEK[k]
    log_err = None
    for zone, states in ZONE.items():
        try:
            zones[zone] = _zone(ses, zone, states, t0)
        except Exception as e:
            bad.append(zone)
            log_err = e
    # Laenderwerte (Stand fakten.py) auf den aktuellen Bundeswert von Energy-Charts hochrechnen, wenn vorhanden
    import factsx
    won = (((factsx._STO.get("res") or {}).get("inst") or {}).get("won") or {}).get("gw")
    k = won * 1000 / sum(WIND_LAND.values()) if won else 1.0
    k = k if 0.9 <= k <= 1.4 else 1.0
    for z in zones.values():
        z["cap_on_mw"] = round(z["cap_on_mw"] * k)
    if not zones:
        raise ValueError(f"SMARD: kein Netzgebiet lieferbar ({log_err})")
    # juengste Stunde, fuer die alle vier Gebiete Wind an Land gemeldet haben
    common = set.intersection(*[{h[0] for h in z["hours"]} for z in zones.values()])
    last = max(common) if common else None
    both_low = any_hi = n = 0
    by = [({h[0]: h[1] for h in z["hours"]}, z["cap_on_mw"]) for z in zones.values()]
    for t in sorted(common):
        cf = [m[t] / c for m, c in by]
        n += 1
        both_low += all(c < .10 for c in cf)
        any_hi += any(c >= .30 for c in cf)
    res = {"last": last, "zones": zones, "missing": bad, "hours_common": n, "all_low_h": both_low, "any_high_h": any_hi,
           "cap_on_mw": round(sum(WIND_LAND.values()) * k), "cap_scale": round(k, 3), "cap_off_mw": sum(OFFSHORE.values()), "wind_2pct_gw": WIND_2PCT_GW,
           "source": "SMARD (Bundesnetzagentur), Erzeugung je Regelzone; installiert: MaStR-Auswertung FA Wind und Solar 2025"}
    _RG.update(t=time.time(), res=res, fail_t=0)
    return res
