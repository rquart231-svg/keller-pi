"""Reiter "Stromnetz": Import/Export je Nachbarland und woraus der importierte Strom besteht.

Grenzfluesse: cbpf_flow_<land> (MW, + = Import nach DE, Energy-Charts/ENTSO-E, 15 min) aus VictoriaMetrics,
aeltere Tage aus dem Archiv (Tabelle flow, MWh je Tag, gebaut am PC mit tools/mix_history.py --flows).
Zusammensetzung des Imports: Strommix des Lieferlandes am selben Tag (eu_mix bzw. Archiv). Fehlt der Tag
(z. B. heute, eu_mix laedt erst morgens den Vortag), gilt der juengste Tag davor (bis 7 Tage), sonst ein Richtwert.
Vereinfachung: physikalischer Fluss = Strom aus dem Mix des Nachbarn (Transit durch das Land wird nicht verfolgt).
"""
import json
import time
from datetime import date, datetime, timedelta

import requests
from fastapi import APIRouter, HTTPException

from factsx import mark
from energy import EU_NAMES, FOSSIL, MIX, TZ, VM, archive_rows, co2_g_kwh, eu_days, mix_daily, vm_instant, vm_range

router = APIRouter(prefix="/api/grid")
NEIGH = ["fr", "pl", "cz", "at", "ch", "nl", "be", "dk", "se", "no", "lu"]
COAL = ("Braunkohle", "Steinkohle")
# Richtwerte Strommix 2024 in % (Energy-Charts/Ember, gerundet). Nur wenn fuer ein Land keine Tageswerte da sind.
REF = {
    "fr": {"Kernkraft": 67, "Wasser": 13, "Wind": 9, "Solar": 5, "Gas": 3, "Biomasse": 2, "Sonstige": 1},
    "pl": {"Steinkohle": 40, "Braunkohle": 17, "Gas": 10, "Wind": 15, "Solar": 10, "Biomasse": 6, "Wasser": 2},
    "cz": {"Kernkraft": 40, "Braunkohle": 36, "Steinkohle": 3, "Gas": 5, "Solar": 5, "Wind": 1, "Biomasse": 7, "Wasser": 3},
    "at": {"Wasser": 60, "Wind": 12, "Solar": 9, "Gas": 13, "Biomasse": 5, "Sonstige": 1},
    "ch": {"Wasser": 60, "Kernkraft": 33, "Solar": 6, "Sonstige": 1},
    "nl": {"Gas": 38, "Wind": 30, "Solar": 19, "Steinkohle": 5, "Kernkraft": 3, "Biomasse": 4, "Sonstige": 1},
    "be": {"Kernkraft": 41, "Gas": 23, "Wind": 18, "Solar": 10, "Biomasse": 6, "Sonstige": 2},
    "dk": {"Wind": 58, "Solar": 11, "Biomasse": 22, "Steinkohle": 4, "Gas": 4, "Sonstige": 1},
    "se": {"Wasser": 41, "Kernkraft": 29, "Wind": 25, "Biomasse": 4, "Solar": 1},
    "no": {"Wasser": 88, "Wind": 11, "Sonstige": 1},
    "lu": {"Wind": 30, "Solar": 25, "Biomasse": 30, "Gas": 15},
}
_CACHE = {}


def _day_ts(d: date):
    return datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp()


def _hours(days, lastd):
    """Abgedeckte Stunden: volle Tage mit ihrer echten Laenge, angefangene Tage bis zum juengsten Wert."""
    h = 0.0
    for d in days:
        dd = date.fromisoformat(d)
        t0, t1 = _day_ts(dd), _day_ts(dd + timedelta(days=1))
        last = lastd.get(d)
        h += ((min(t1, last + 900) if last and last + 900 < t1 - 1800 else t1) - t0) / 3600
    return round(h, 2)


def day_flows(a: date, b: date, last=None):
    """{(land, "JJJJ-MM-TT"): [Import MWh, Export MWh]} fuer [a, b]; VictoriaMetrics hat Vorrang vor dem Archiv."""
    out = {}
    last = {} if last is None else last     # Tag -> juengster Zeitpunkt aus VictoriaMetrics
    r = requests.get(f"{VM}/api/v1/export", timeout=60, params={
        "match[]": '{__name__=~"cbpf_flow_.*"}', "start": int(_day_ts(a)) - 1, "end": int(_day_ts(b + timedelta(days=1))) - 1})
    r.raise_for_status()
    for line in r.text.splitlines():
        if not line.strip():
            continue
        ser = json.loads(line)
        cc = ser["metric"]["__name__"][len("cbpf_flow_"):]
        if cc not in NEIGH:
            continue
        seen = set()
        for ts, v in zip(ser["timestamps"], ser["values"]):
            ts = round(ts / 1000) * 1000        # Marktwerte liegen bis 100 ms vor der vollen Viertelstunde
            if ts in seen:      # doppelt geschriebene Zeitpunkte nur einmal zaehlen
                continue
            seen.add(ts)
            d = datetime.fromtimestamp(ts / 1000, TZ).date().isoformat()
            last[d] = max(last.get(d, 0), ts / 1000)
            x = out.setdefault((cc, d), [0.0, 0.0])
            x[0 if v > 0 else 1] += abs(v) * 0.25      # 15-min-Werte, MW -> MWh
    try:
        rows = archive_rows("SELECT cc, day, imp, exp FROM flow WHERE day BETWEEN ? AND ?", (a.isoformat(), b.isoformat()))
    except Exception:       # aelteres Archiv ohne Tabelle flow
        rows = []
    for cc, d, imp, exp in rows:
        if cc in NEIGH and (cc, d) not in out:
            out[(cc, d)] = [imp or 0.0, exp or 0.0]
    return out


def _mix_for(mixes, cc, d: date):
    """Strommix eines Landes fuer einen Tag -> ({kategorie: Anteil 0..1}, Art "tag" | "vortag" | "richtwert")."""
    for back in range(8):
        cats = mixes.get((cc, (d - timedelta(days=back)).isoformat()))
        tot = sum(cats.values()) if cats else 0
        if tot > 0:
            return {k: v / tot for k, v in cats.items()}, "tag" if back == 0 else "vortag"
    ref = REF.get(cc, {"Sonstige": 100})
    return {k: v / 100 for k, v in ref.items()}, "richtwert"


def _now():
    """Juengster Grenzfluss je Land (MW) und dessen Zeitpunkt. Die Quelle (ENTSO-E ueber Energy-Charts) liefert oft erst
    nach 2..4 h, daher bis 12 h zurueck suchen; die Oberflaeche zeigt den Stand dazu."""
    res = vm_instant('last_over_time({__name__=~"cbpf_flow_.*"}[12h])')
    flows, t = {}, None
    ts = vm_instant('tlast_over_time({__name__="cbpf_flow_sum"}[12h])')
    if ts:
        t = round(float(ts[0]["value"][1]))
    for s in res:
        cc = s["metric"]["__name__"][len("cbpf_flow_"):]
        flows[cc] = round(float(s["value"][1]))
    fresh = t is not None and time.time() - t < 6 * 3600
    mark("Grenzflüsse (ENTSO-E über Energy-Charts)", fresh, None if fresh else ValueError("älter als 6 h"))
    return {"t": t, "flows": flows, "sum": flows.pop("sum", None)}


@router.get("/flows")
def flows(start: str | None = None, end: str | None = None):
    """Import/Export je Nachbarland im Zeitraum [start, end] (Tage, beide inklusive; Standard heute) mit
    Kernkraft-, Kohle- und CO2-Anteil des importierten Stroms."""
    today = datetime.now(TZ).date()
    try:
        a = date.fromisoformat(start) if start else today
        b = date.fromisoformat(end) if end else a
    except ValueError:
        raise HTTPException(400, "Datum als JJJJ-MM-TT")
    if b < a or (b - a).days > 400:
        raise HTTPException(400, "ungültiger Zeitraum")
    key = (a, b)
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < (600 if b >= today - timedelta(days=1) else 86400):
        return hit[1]
    lastd = {}
    fl = day_flows(a, b, lastd)
    fallback = False
    if not start and not fl:          # kurz nach Mitternacht hat heute noch keine Werte (Quelle verzoegert): gestern zeigen
        a = b = today - timedelta(days=1)
        fl, fallback = day_flows(a, b, lastd), True
    mixes = eu_days(a - timedelta(days=7), b)
    per = {}
    days_with = set()
    for (cc, d), (imp, exp) in fl.items():
        days_with.add(d)
        shares, kind = _mix_for(mixes, cc, date.fromisoformat(d))
        x = per.setdefault(cc, {"imp": 0.0, "exp": 0.0, "cats": {}, "kinds": set()})
        x["imp"] += imp
        x["exp"] += exp
        if imp > 0:
            x["kinds"].add(kind)
            for k, s in shares.items():
                x["cats"][k] = x["cats"].get(k, 0) + imp * s
    rows, tot = [], {"imp": 0.0, "exp": 0.0, "cats": {}}
    for cc in NEIGH:            # Laender ohne Fluss im Zeitraum trotzdem zeigen (Karte braucht ihren Mix)
        per.setdefault(cc, {"imp": 0.0, "exp": 0.0, "cats": {}, "kinds": set()})
    for cc, x in per.items():
        own, own_kind = _mix_for(mixes, cc, b)
        top = max(own, key=own.get)
        g = co2_g_kwh(x["cats"]) if x["cats"] else None
        rows.append({"cc": cc, "name": EU_NAMES.get(cc, cc.upper()),
                     "imp": round(x["imp"]), "exp": round(x["exp"]), "net": round(x["imp"] - x["exp"]),
                     "nuclear": round(x["cats"].get("Kernkraft", 0)), "coal": round(sum(x["cats"].get(c, 0) for c in COAL)),
                     "fossil": round(sum(x["cats"].get(c, 0) for c in FOSSIL)),
                     "ws": round(x["cats"].get("Wind", 0) + x["cats"].get("Solar", 0)),
                     "g_kwh": round(g) if g is not None else None,
                     "co2_t": round(x["imp"] * g / 1000) if g is not None else 0,
                     "mix": "richtwert" if "richtwert" in x["kinds"] else "vortag" if "vortag" in x["kinds"] else "tag",
                     "own": {"top": top, "nuclear": round(100 * own.get("Kernkraft", 0)),
                             "coal": round(100 * sum(own.get(c, 0) for c in COAL)),
                             "ws": round(100 * (own.get("Wind", 0) + own.get("Solar", 0))),
                             "g_kwh": round(co2_g_kwh(own) or 0), "kind": own_kind}})
        tot["imp"] += x["imp"]
        tot["exp"] += x["exp"]
        for k, v in x["cats"].items():
            tot["cats"][k] = tot["cats"].get(k, 0) + v
    rows.sort(key=lambda r: -r["net"])
    c = tot["cats"]
    g = co2_g_kwh(c) if c else None
    res = {"start": a.isoformat(), "end": b.isoformat(), "days": (b - a).days + 1, "days_with_data": len(days_with), "span_h": _hours(days_with, lastd), "fallback": fallback,
           "countries": rows,
           "total": {"imp": round(tot["imp"]), "exp": round(tot["exp"]), "net": round(tot["imp"] - tot["exp"]),
                     "nuclear": round(c.get("Kernkraft", 0)), "coal": round(sum(c.get(k, 0) for k in COAL)),
                     "gas": round(c.get("Gas", 0)), "ws": round(c.get("Wind", 0) + c.get("Solar", 0)),
                     "fossil": round(sum(c.get(k, 0) for k in FOSSIL)),
                     "g_kwh": round(g) if g is not None else None,
                     "co2_t": round(sum(r["co2_t"] for r in rows))},
           "cats": [{"name": m[0], "color": m[1]} for m in MIX],
           "mix_imp": {k: round(v) for k, v in sorted(c.items(), key=lambda kv: -kv[1])}}
    if a == b:      # Tagesverlauf: Saldo je Stunde und Land (MW)
        s0 = _day_ts(a)
        sr = vm_range('avg_over_time({__name__=~"cbpf_flow_.*"}[1h])', s0 + 3599, min(s0 + 86400, time.time() + 3600), 3600)
        hours = {}
        for ser in sr:
            cc = ser["metric"]["__name__"][len("cbpf_flow_"):]
            for t, v in ser["values"]:
                hours.setdefault(int(float(t)) - 3599, {})[cc] = round(float(v))
        res["hours"] = [{"t": t, **v} for t, v in sorted(hours.items())]
    try:
        res["now"] = _now()
    except Exception:
        res["now"] = None
    _CACHE.clear() if len(_CACHE) > 50 else None
    _CACHE[key] = (time.time(), res)
    return res


@router.get("/capacity")
def capacity():
    """Installierte Leistung Deutschland je Mix-Kategorie (MW, juengstes Jahr im Archiv, Energy-Charts) fuer die
    Auslastung je Quelle. Leer, wenn das Archiv keine Tabelle cap hat."""
    try:
        rows = archive_rows("SELECT year, key, mw FROM cap WHERE cc='de'")
    except Exception:
        rows = []
    if not rows:
        return {"year": None, "mw": {}}
    y = max(r[0] for r in rows if r[0] <= datetime.now(TZ).year)
    out = {}
    for yr, key, mw in rows:
        if yr != y:
            continue
        k = "solar" if key == "solar_ac" else key
        if key == "solar" and any(r[1] == "solar_ac" and r[0] == y for r in rows):
            continue      # Wechselrichter-Leistung (AC) passt zur gemessenen Einspeisung
        m = next((m for m in MIX if k in m[4]), None)
        if m and mw > 0:
            out[m[0]] = out.get(m[0], 0) + mw
    return {"year": y, "mw": {k: round(v) for k, v in out.items()}}


@router.get("/freq")
def freq():
    """Juengste gemessene Netzfrequenz am Hausanschluss (Deye, ~2 s) fuer das Netzbrummen. Nur ein Wert, sehr leicht."""
    res = vm_instant("last_over_time(deye_grid_frequency[30s])")
    if not res:
        return {"hz": None, "t": None}
    t, v = res[0]["value"]
    return {"hz": round(float(v), 4), "t": float(t)}


_LIVE = {"t": 0, "res": None}


@router.get("/live")
def live():
    """Leitstand: Verbrauch Deutschland (Energy-Charts "Load") jetzt + je Stunde heute, Netzfrequenz am Haus der letzten
    30 min in 5-s-Schritten mit Trend. Frequenz frisch, Verbrauch 60 s zwischengespeichert."""
    now = time.time()
    res = {}
    if _LIVE["res"] and now - _LIVE["t"] < 60:
        res.update(_LIVE["res"])
    else:
        ld = vm_instant('last_over_time(energy_charts_power_load[3h])')
        lt = vm_instant('tlast_over_time(energy_charts_power_load[3h])')
        d0 = _day_ts(datetime.now(TZ).date())
        hrs = vm_range('avg_over_time(energy_charts_power_load[1h])', d0 + 3599, now + 3600, 3600)
        res = {"load": round(float(ld[0]["value"][1])) if ld else None,
               "load_t": round(float(lt[0]["value"][1])) if lt else None,
               "load_hours": [[int(float(t)) - 3599, round(float(v))] for t, v in (hrs[0]["values"] if hrs else [])]}
        _LIVE.update(t=now, res=dict(res))
    fr = vm_range("deye_grid_frequency", now - 1800, now, 5)
    pts = [[int(float(t)), round(float(v), 4)] for t, v in (fr[0]["values"] if fr else [])]
    res["freq"] = pts
    tail = [p for p in pts if p[0] >= now - 60]
    res["freq_trend"] = round((tail[-1][1] - tail[0][1]) * 1000 / max(1, tail[-1][0] - tail[0][0]), 2) if len(tail) >= 2 else None
    return res


# --------------------------------------------------------------------------- Faktencheck
_FACTS = {"t": 0, "res": None, "neg": {}}
EC_PRICE = "https://api.energy-charts.info/price"


def _neg_hours(year):
    """Stunden mit negativem bzw. sehr hohem Day-Ahead-Preis je Monat (Energy-Charts, DE-LU). Abgeschlossene Jahre
    werden einmal geladen, das laufende Jahr hoechstens alle 12 h (je Jahr ein Abruf)."""
    now = datetime.now(TZ)
    c = _FACTS["neg"].get(year)
    if c and (year < now.year or time.time() - c["t"] < 12 * 3600):
        return c["res"]
    r = requests.get(EC_PRICE, timeout=40, params={"bzn": "DE-LU", "start": f"{year}-01-01", "end": f"{year}-12-31"})
    r.raise_for_status()
    j = r.json()
    ts, pr = j.get("unix_seconds") or [], j.get("price") or []
    neg, high, n = [0.0] * 12, [0.0] * 12, [0.0] * 12
    step = 1
    for i, (t, p) in enumerate(zip(ts, pr)):
        # Dauer je Punkt einzeln: 2025 wechselt der Markt am 1. Oktober von Stunden- auf Viertelstundenpreise
        if i + 1 < len(ts) and ts[i + 1] - t <= 3600:
            step = (ts[i + 1] - t) / 3600
        if p is None:
            continue
        m = datetime.fromtimestamp(t, TZ).month - 1
        n[m] += step
        if p < 0:
            neg[m] += step
        elif p >= 200:          # 20 ct/kWh an der Boerse
            high[m] += step
    res = {"neg": [round(x) for x in neg], "high": [round(x) for x in high], "hours": [round(x) for x in n]}
    _FACTS["neg"][year] = {"t": time.time(), "res": res}
    return res


@router.get("/facts")
def facts():
    """Faktencheck: je Jahr seit 2015 Anteil Wind+Solar, fossile Erzeugung, CO2 (aus dem Strommix-Archiv) und
    Stunden mit negativem/sehr hohem Boersenpreis im laufenden und im Vorjahr. Cache 1 h."""
    if _FACTS["res"] and time.time() - _FACTS["t"] < 3600:
        return _FACTS["res"]
    years = {}
    for x in mix_daily():
        y = years.setdefault(x[0].year, {"days": 0, "cats": {}})
        y["days"] += 1
        for k, v in x[4].items():
            y["cats"][k] = y["cats"].get(k, 0) + v
    rows = []
    for yr in sorted(years):
        c, n = years[yr]["cats"], years[yr]["days"]
        tot = sum(c.values())
        if n < 20 or not tot:
            continue
        g = co2_g_kwh(c) or 0
        h = n * 24                                       # Stunden mit Daten -> Durchschnittsleistung (MWh / h / 1000 = GW)
        rows.append({"year": yr, "days": n, "twh": round(tot / 1e6, 1), "ws": round(100 * (c.get("Wind", 0) + c.get("Solar", 0)) / tot, 1),
                     # Wind und Solar getrennt (Nutzer 23.12.): Anteil und tatsaechlich eingespeiste Durchschnittsleistung
                     "wind": round(100 * c.get("Wind", 0) / tot, 1), "solar": round(100 * c.get("Solar", 0) / tot, 1),
                     "wind_gw": round(c.get("Wind", 0) / h / 1000, 2), "solar_gw": round(c.get("Solar", 0) / h / 1000, 2),
                     "fossil": round(100 * sum(c.get(k, 0) for k in FOSSIL) / tot, 1), "coal": round(100 * (c.get("Braunkohle", 0) + c.get("Steinkohle", 0)) / tot, 1),
                     "nuclear": round(100 * c.get("Kernkraft", 0) / tot, 1), "g_kwh": round(g), "co2_mt": round(g * tot / 1e9, 1)})
    y0 = datetime.now(TZ).year
    neg = {}
    for yr in (y0 - 1, y0):
        try:
            neg[yr] = _neg_hours(yr)
            mark("Börsenpreise (Energy-Charts)", True)
        except Exception as e:
            mark("Börsenpreise (Energy-Charts)", False, e)
            old = _FACTS["neg"].get(yr)
            if old:
                neg[yr] = old["res"]
    res = {"years": rows, "neg": neg,
           "price_parts": {"source": "BDEW-Strompreisanalyse 10/2026, Haushalt 3.500 kWh/Jahr", "total": 37.3,
                           "parts": [["Beschaffung und Vertrieb", 15.41], ["Netzentgelte", 9.24], ["Mehrwertsteuer", 5.95],
                                     ["Stromsteuer", 2.05], ["Konzessionsabgabe", 1.67], ["Umlagen (Netznutzung, Offshore, KWKG)", 2.95]]}}
    _FACTS.update(t=time.time(), res=res)
    return res
