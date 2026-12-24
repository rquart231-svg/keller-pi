"""Energie-Auswertung fuer die Startseite und die Detailseiten.

Quelle: VictoriaMetrics (Langzeitspeicher, PromQL/MetricsQL). Charts bekommen NIE Rohdaten,
sondern immer verdichtete Stufen, die VictoriaMetrics selbst rechnet (Pi 3 schonen):
    bis 6 h -> 1 min,  bis 3 Tage -> 15 min,  bis 35 Tage -> 1 h,  darueber -> 1 Tag
je Punkt Mittel, Min und Max.

Metriknamen im Speicher: <quelle>_<wert>, z. B. deye_grid_power, energy_charts_price_day_ahead,
smard_price_day_ahead_de_lu, energy_charts_power_solar, smard_gen_solar.

Preise: Boersenpreis (Day-Ahead DE-LU) in ct/kWh netto. Dynamischer Endpreis = Was-waere-wenn aus
amtlichen Bestandteilen (config/app.yaml -> tariff.dynamic), Festpreis = echter Tarif.
"""
import json
import os
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import requests
import yaml
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api")
TZ = ZoneInfo("Europe/Berlin")
VM = os.environ.get("TSDB_URL", "http://victoriametrics:8428")
_ok = re.compile(r"^[a-z0-9_]+$")

# Virtuelle Messgroessen: Name -> MetricsQL-Ausdruck (je Rohpunkt), fuer Charts
VIRTUAL = {
    "pv": "(deye_pv1_power + deye_pv2_power)",  # 2 MPPT
    "dach1": "deye_pv1_power",  # MPPT1 = Carport S1+S2
    "price": "energy_charts_price_day_ahead or smard_price_day_ahead_de_lu",
    "gridside_load": "clamp_min(deye_grid_power - ((deye_internal_power < 40000) > -40000), 0)",
}

# Strommix: Kategorie -> (Farbe, wetterabhängig = nur Wind und Solar (Nutzer 08.12.: Biomasse/Wasser sind regelbar und zählen nicht mit), CO2 g/kWh direkt (UBA fuer 2025, vorlaeufig; Sonstige 600 = eigene Annahme), Energy-Charts-Schluessel, SMARD-Schluessel)
MIX = [
    ("Wind", "#3b82c4", True, 0, ["wind_onshore", "wind_offshore"], ["gen_wind_onshore", "gen_wind_offshore"]),
    ("Solar", "#e0a21a", True, 0, ["solar"], ["gen_solar"]),
    ("Biomasse", "#5e9e48", False, 0, ["biomass"], ["gen_biomass"]),
    ("Wasser", "#38a3a5", False, 0, ["hydro_run_of_river", "hydro_water_reservoir", "geothermal"], ["gen_hydro", "gen_other_renewable"]),
    ("Gas", "#c47a3b", False, 394, ["fossil_gas", "fossil_coal_derived_gas"], ["gen_gas"]),
    ("Steinkohle", "#6b6b6b", False, 860, ["fossil_hard_coal"], ["gen_hard_coal"]),
    ("Braunkohle", "#7a5230", False, 1119, ["fossil_brown_coal_lignite"], ["gen_lignite"]),
    ("Pumpspeicher", "#8f7cc9", False, 0, ["hydro_pumped_storage"], ["gen_pumped_storage"]),
    ("Kernkraft", "#c25b9b", False, 0, ["nuclear"], ["gen_nuclear"]),
    ("Sonstige", "#a3a3a3", False, 600, ["fossil_oil", "fossil_peat", "others", "waste"], ["gen_other_conventional"]),
]


@lru_cache
def cfg():
    return yaml.safe_load(open("config/app.yaml"))


# ---------------------------------------------------------------- VictoriaMetrics
def vm_range(query, start, end, step):
    r = requests.get(f"{VM}/api/v1/query_range", timeout=20,
                     params={"query": query, "start": int(start), "end": int(end), "step": f"{int(step)}s"})
    r.raise_for_status()
    return r.json()["data"]["result"]


def vm_instant(query, t=None):
    p = {"query": query}
    if t is not None:
        p["time"] = int(t)
    r = requests.get(f"{VM}/api/v1/query", params=p, timeout=20)
    r.raise_for_status()
    return r.json()["data"]["result"]


def one(query, t=None):
    res = vm_instant(query, t)
    return float(res[0]["value"][1]) if res else None


def pick_step(span_s):
    if span_s <= 6 * 3600:
        return 60
    if span_s <= 3 * 86400:
        return 900
    if span_s <= 35 * 86400:
        return 3600
    return 86400


def expr(key):
    """Schluessel -> MetricsQL. Ohne Quellen-Praefix ist ein Deye-Wert gemeint (z. B. grid_power)."""
    if key in VIRTUAL:
        return VIRTUAL[key]
    if not _ok.match(key):
        raise HTTPException(400, "ungueltiger Name")
    m = key if key.startswith(("deye_", "smard_", "energy_charts_")) else "deye_" + key
    if m in BAD_SIGN:
        return f"(({m} < 40000) > -40000)"
    return m


# Bis 08.12.2026 wurden diese Werte bei kleinen negativen Leistungen falsch gelesen (65528 statt -8,
# -65534 statt +2, Sammler-Fix b85f0c0). Die alten Fehlpunkte stehen noch im Speicher und werden beim
# Lesen ausgeblendet (|Wert| > 40 kW ist am 35-A-Anschluss unmoeglich).
BAD_SIGN = {f"deye_{k}" for k in ("meter_power", "meter_l1_power", "meter_l2_power", "meter_l3_power",
                                   "internal_power", "x_grid_internal_ct1_power", "x_grid_internal_ct2_power",
                                   "x_grid_internal_ct3_power")}


def local_day(d: str | None):
    day = date.fromisoformat(d) if d else datetime.now(TZ).date()
    start = datetime(day.year, day.month, day.day, tzinfo=TZ)
    end = start + timedelta(days=1)
    return day, start.timestamp(), end.timestamp()


# ---------------------------------------------------------------- Tarif
def fixed_ct():
    return cfg()["tariff"]["fixed"]["ct_kwh"]


def fixed_day_eur():
    return cfg()["tariff"]["fixed"]["monthly_eur"] * 12 / 365


def dyn_parts(t=None):
    """Bestandteile des dynamischen Tarifs, wie sie zum Zeitpunkt t (Unix, None = jetzt) gelten. Aenderungen zu einem
    Stichtag stehen in config/app.yaml unter tariff.dynamic.ab, damit Rueckblicke mit den alten Werten rechnen."""
    d = dict(cfg()["tariff"]["dynamic"])
    day = datetime.fromtimestamp(time.time() if t is None else t, TZ).date()
    for ab, neu in sorted((d.pop("ab", None) or {}).items()):
        if day >= ab:
            d.update(neu)
    return d


def dyn_config():
    """Bestandteile fuer den Browser: Grundwerte und Stichtage als Unix-Zeit, damit auch dort jeder Tag richtig rechnet."""
    d = dict(cfg()["tariff"]["dynamic"])
    d["ab"] = [{"t": int(datetime(a.year, a.month, a.day, tzinfo=TZ).timestamp()), **neu}
               for a, neu in sorted((d.get("ab") or {}).items())]
    return d


def dyn_end(spot_ct, t=None):
    """Dynamischer Endpreis brutto aus Boersenpreis (netto) + amtlichen Bestandteilen, die zum Zeitpunkt t gelten."""
    d = dyn_parts(t)
    net = spot_ct + d["netzentgelt"] + d["umlagen"] + d["konzessionsabgabe"] + d["stromsteuer"] + d.get("marge", 0)
    return net * (1 + d["mwst"] / 100)


def feed_in_ct():
    return cfg()["feed_in"]["ct_kwh"]


# ---------------------------------------------------------------- Endpunkte
@router.get("/series")
def series(keys: str, start: float | None = None, end: float | None = None, hours: float | None = None,
           step: int | None = None):
    """Verdichtete Zeitreihen: je Schluessel Liste [t, mittel, min, max]. Stufe richtet sich nach der Spanne
    (oder `step`, aber nie mehr als 1500 Punkte je Reihe)."""
    end = min(end or time.time(), time.time())
    start = max(start or end - (hours or 24) * 3600, end - 400 * 86400)   # nie mehr als gut ein Jahr Rohdaten lesen
    span = max(60, end - start)
    step = max(60, int(step), int(span // 1500)) if step else pick_step(span)
    out = {"step": step, "start": start, "end": end, "series": {}}
    if end <= start:
        return out
    for k in keys.split(",")[:6]:
        e = expr(k.strip())
        w = f"{step}s"
        # rollup liefert min/max/avg in EINEM Durchlauf; Subquery fuer zusammengesetzte Ausdruecke
        inner = f"({e})[{w}:{min(step, 30)}s]" if (k in VIRTUAL) else f"{e}[{w}]"
        res = vm_range(f"rollup({inner})", start + step, end + step, step)
        pts = {}
        for s in res:
            kind = s["metric"].get("rollup")
            for t, v in s["values"]:
                pts.setdefault(float(t) - step, {})[kind] = round(float(v), 3)
        out["series"][k] = [[t, p.get("avg"), p.get("min"), p.get("max")] for t, p in sorted(pts.items())]
    return out


def day_slots(start, end):
    """Boersenpreis je Viertelstunde (ct/kWh) zwischen start und end -> {slot_start: ct}."""
    # Genau auf den Viertelstunden abfragen: VictoriaMetrics rundet start/end ab 50 Punkten auf Vielfache der Schrittweite.
    # Mit start + 1 landete dadurch jeder Preis eine Viertelstunde zu frueh, und 23:45 fehlte (24.12.2026).
    res = vm_range(f"last_over_time(({VIRTUAL['price']})[15m])", start, end - 1, 900)
    out = {}
    for s in res[:1]:
        for t, v in s["values"]:
            out[int(float(t))] = float(v)
    return out


def import_slots(start, end):
    """Netzbezug je Viertelstunde in kWh (aus Netzleistung, nur positive Anteile)."""
    q = "avg_over_time(clamp_min(deye_grid_power, 0)[15m:30s])"
    res = vm_range(q, start + 900, min(end, time.time() + 900), 900)
    out = {}
    for s in res[:1]:
        for t, v in s["values"]:
            out[int(float(t) - 900)] = float(v) * 0.25 / 1000
    return out


@router.get("/prices")
def prices(day: str | None = None):
    """Boersenpreis eines Tages (96 Viertelstunden) + dyn. Endpreis + eigene Kosten fest vs. dynamisch."""
    d, s, e = local_day(day)
    spot = day_slots(s, e)
    imp = import_slots(s, e)
    fx = fixed_ct()
    slots = []
    for t in range(int(s), int(e), 900):
        p = spot.get(t)
        slots.append({"t": t, "spot": p, "dyn": None if p is None else round(dyn_end(p, t), 2),
                      "kwh": round(imp[t], 4) if t in imp else None})
    have = [x for x in slots if x["dyn"] is not None]
    now = time.time()
    cur = next((x for x in slots if x["t"] <= now < x["t"] + 900), None)
    res = {"day": d.isoformat(), "fixed": fx, "slots": slots}
    if have:
        dyn = [x["dyn"] for x in have]
        res["stats"] = {
            "spot_avg": round(sum(x["spot"] for x in have) / len(have), 2),
            "spot_min": min(x["spot"] for x in have), "spot_max": max(x["spot"] for x in have),
            "dyn_avg": round(sum(dyn) / len(dyn), 2),
            "cheaper_share": round(100 * sum(1 for v in dyn if v < fx) / len(dyn)),
            "negative": sum(1 for x in have if x["spot"] < 0),
        }
        # guenstigstes und teuerstes 2-Stunden-Fenster (8 Viertelstunden) fuer Hinweise
        if len(have) >= 8:
            win = [(sum(x["dyn"] for x in have[i:i + 8]) / 8, have[i]["t"]) for i in range(len(have) - 7)]
            lo, hi = min(win), max(win)
            res["stats"]["best2h"] = {"t": lo[1], "ct": round(lo[0], 2)}
            res["stats"]["worst2h"] = {"t": hi[1], "ct": round(hi[0], 2)}
    if cur and cur["spot"] is not None:
        res["now"] = cur
    used = [x for x in slots if x["kwh"] is not None and x["dyn"] is not None]
    if used:
        kwh = sum(x["kwh"] for x in used)
        res["mine"] = {"kwh": round(kwh, 3), "fixed_eur": round(kwh * fx / 100, 2),
                       "dyn_eur": round(sum(x["kwh"] * x["dyn"] for x in used) / 100, 2)}
    return res


def _mix_from(res, prefix, idx):
    """Ordnet Zeitreihen den Kategorien zu -> {t: {kategorie: MW}}."""
    by = {}
    for s in res:
        name = s["metric"]["__name__"][len(prefix):]
        cat = next((m[0] for m in MIX if name in m[idx]), None)
        if not cat:
            continue
        for t, v in s["values"]:
            slot = by.setdefault(float(t), {})
            slot[cat] = slot.get(cat, 0) + max(0.0, float(v))
    return by


@router.get("/mix")
def mix(day: str | None = None):
    """Strommix Deutschland (oeffentliche Nettoerzeugung) je Stunde eines Tages, Anteil Wind + Solar (wetterabhängig), CO2."""
    d, s, e = local_day(day)
    e = min(e, time.time() + 3600)
    src = "Energy-Charts (Fraunhofer ISE)"
    # 1 s vor der vollen Stunde abfragen: Das Fenster ist (t-1h, t], der Wert mit Startzeit 13:00 gehoert nicht zu Stunde 12
    res = vm_range('avg_over_time({__name__=~"energy_charts_power_.*"}[1h])', s + 3599, e, 3600)
    by = _mix_from(res, "energy_charts_power_", 4)
    if not by:
        src = "SMARD (Bundesnetzagentur)"
        res = vm_range('avg_over_time({__name__=~"smard_gen_.*"}[1h])', s + 3599, e, 3600)
        by = _mix_from(res, "smard_", 5)
    hours = []
    for t, cats in sorted(by.items()):
        tot = sum(cats.values()) or 1
        ren = sum(v for k, v in cats.items() if next(m for m in MIX if m[0] == k)[2])
        co2 = co2_g_kwh(cats) or 0
        hours.append({"t": t - 3599, "mw": {k: round(v) for k, v in cats.items()},
                      "ren": round(100 * ren / tot, 1), "co2": round(co2)})
    if not hours and day is None:
        # kurz nach Mitternacht hat der neue Tag noch keine Werte (Energy-Charts/SMARD ~1-2 h Verzug): Vortag zeigen
        r = mix((d - timedelta(days=1)).isoformat())
        r["fallback"] = True
        return r
    return {"day": d.isoformat(), "source": src, "hours": hours,
            "cats": [{"name": m[0], "color": m[1], "ren": m[2]} for m in MIX],
            "now": hours[-1] if hours else None}


# ---------------------------------------------------------------- Dunkelflauten (Strommix je Tag)
_DAILY = {"t": 0, "days": None}
# Archiv der Tageswerte seit 2015 (SQLite, am PC gebaut mit tools/mix_history.py und nach data/web kopiert).
# Bewusst NICHT in VictoriaMetrics: das Einschreiben alter Monate bringt den Pi 3 (1 GB) zum Absturz (16.12.).
ARCHIVE = os.environ.get("MIX_ARCHIVE", "data/mix_history.sqlite")


def archive_rows(sql, args=()):
    """Zeilen (land, tag, schluessel, MWh) aus dem Archiv; leer, wenn es (noch) kein Archiv gibt."""
    if not os.path.exists(ARCHIVE):
        return []
    con = sqlite3.connect(f"file:{ARCHIVE}?mode=ro", uri=True)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def _cat(name, idx):
    return next((m for m in MIX if name in m[idx]), None)


def _share_add(days, d, src, m, v):
    """Summiert je Tag und Quelle: gesamt, Wind+Solar, alle Erneuerbaren, MWh je Kategorie (v in MWh je Tag)."""
    if not m or v is None or v < 0:
        return
    x = days.setdefault(d, {}).setdefault(src, [0.0, 0.0, 0.0, {}])
    x[0] += v
    if m[2]:
        x[1] += v
    if m[0] in ("Wind", "Solar", "Biomasse", "Wasser"):
        x[2] += v
    x[3][m[0]] = x[3].get(m[0], 0) + v


FOSSIL = ("Braunkohle", "Steinkohle", "Gas", "Sonstige")
NUCLEAR_LC = 12      # g CO2/kWh Kernkraft ueber den Lebenszyklus (IPCC AR5, Median)


def co2_g_kwh(cats):
    """Direkte CO2-Intensitaet g/kWh aus {kategorie: MWh} (UBA-Werte je Energietraeger, Kernkraft/EE = 0).
    Pumpspeicher zaehlen nicht mit: Ihr Strom wurde vorher schon erzeugt und steckt in den anderen Kategorien."""
    cats = {k: v for k, v in cats.items() if k != "Pumpspeicher"}
    tot = sum(cats.values())
    return sum(v * next(m[3] for m in MIX if m[0] == k) for k, v in cats.items()) / tot if tot else None


_CAP = {"t": 0, "years": None}


def cap_ws(d):
    """Installierte Leistung Wind + Solar in Deutschland (MW) an einem Tag: Jahresendwerte von Energy-Charts aus dem
    Archiv (Tabelle cap), dazwischen linear. None, wenn keine Leistungsdaten da sind."""
    if _CAP["years"] is None or time.time() - _CAP["t"] > 3600:
        yrs = {}
        try:
            for y, key, mw in archive_rows("SELECT year, key, mw FROM cap WHERE cc='de'"):
                # Solar AC (Wechselrichter-Leistung) passt zur gemessenen Einspeisung; "solar" = aelteres Format
                if key in ("wind_onshore", "wind_offshore", "solar_ac", "solar") and mw > 0:
                    yrs[int(y)] = yrs.get(int(y), 0) + mw
        except sqlite3.Error:
            pass
        yrs = {y: v for y, v in yrs.items() if y <= datetime.now(TZ).year}
        _CAP.update(t=time.time(), years=yrs)
    yrs = _CAP["years"]
    if not yrs:
        return None
    end = yrs.get(d.year) or yrs[max(y for y in yrs if y <= d.year)] if any(y <= d.year for y in yrs) else yrs[min(yrs)]
    start = yrs.get(d.year - 1, end)
    f = (d - date(d.year, 1, 1)).days / 365
    return start + (end - start) * f


# Ohne diese Kategorien ist ein Tageswert aus Stundenwerten wertlos (Solar fehlt hier: nachts manchmal ohne Wert)
MUST = ("Wind", "Braunkohle", "Steinkohle", "Gas", "Biomasse")


def mix_daily():
    """Anteil Wind+Solar und aller Erneuerbaren je Kalendertag, so weit gespeichert (SMARD-Tageswerte seit 2015,
    Luecken und die juengsten Tage aus den Stunden-/Viertelstundenwerten von SMARD bzw. Energy-Charts).
    Der laufende Tag zaehlt nicht (unvollstaendig). Ergebnis 1 h zwischengespeichert. -> [(date, ws %, ren %, quelle)]"""
    if _DAILY["days"] is not None and time.time() - _DAILY["t"] < 3600:
        return _DAILY["days"]
    today = datetime.now(TZ).date()
    days, cover = {}, {}
    # 0) Archiv (SMARD-Tageswerte seit 2015)
    for cc, d, key, v in archive_rows("SELECT cc, day, key, mwh FROM day WHERE cc='de'"):
        _share_add(days, date.fromisoformat(d), "SMARD Tageswerte", _cat(key, 5), v)
    # 1) amtliche Tagessummen in VictoriaMetrics (nur juengere Tage; Rohpunkte, genau ein Punkt je Tag)
    r = requests.get(f"{VM}/api/v1/export", timeout=60, params={
        "match[]": '{__name__=~"smard_day_gen_.*"}', "start": int(datetime(2015, 1, 1, tzinfo=TZ).timestamp()) - 86400})
    r.raise_for_status()
    for line in r.text.splitlines():
        if not line.strip():
            continue
        ser = json.loads(line)
        m = _cat(ser["metric"]["__name__"][len("smard_day_"):], 5)
        for ts, v in zip(ser["timestamps"], ser["values"]):
            d = datetime.fromtimestamp(ts / 1000 + 7200, TZ).date()   # +2 h: Tagesbeginn robust bei Sommerzeit
            _share_add(days, d, "SMARD Tageswerte VM", m, v)
    # 2) Tagesmittel aus den feineren Werten fuer die letzten 400 Tage (falls Tageswerte fehlen oder noch nicht da sind)
    first = today - timedelta(days=400)
    s0 = datetime(first.year, first.month, first.day, tzinfo=TZ).timestamp() + 86400
    e0 = datetime(today.year, today.month, today.day, tzinfo=TZ).timestamp()
    for prefix, idx, src in (("smard_", 5, "SMARD"), ("energy_charts_power_", 4, "Energy-Charts")):
        sel = f'{{__name__=~"{prefix}{"gen_" if idx == 5 else ""}.*"}}'

        def tage(query):
            # end + 1 h: ab der Sommerzeit liegen die 24-h-Schritte bei 1 Uhr, sonst fehlte im April der gestrige Tag
            rq = requests.get(f"{VM}/api/v1/query_range", timeout=60, params={
                "query": query, "start": int(s0) - 1, "end": int(e0) + 3600, "step": "86400s", "nocache": 1})
            rq.raise_for_status()
            for ser in rq.json()["data"]["result"]:
                m = _cat(ser["metric"]["__name__"][len(prefix):], idx)
                for t, v in ser["values"]:
                    yield m, datetime.fromtimestamp(float(t) - 7200, TZ).date(), float(v)
        for m, d, v in tage(f"avg_over_time({sel}[1d])"):
            _share_add(days, d, src, m, v * 24)              # mittlere MW -> MWh je Tag
        # Stunden mit Daten je Tag und Kategorie: Ein halber Tag darf nicht auf 24 h hochgerechnet werden
        for m, d, v in tage(f"count_over_time(last_over_time({sel}[1h])[1d:1h]) keep_metric_names"):
            if m:
                x = cover.setdefault((d, src), {})
                x[m[0]] = max(x.get(m[0], 0), v)
    out = []
    for d in sorted(days):
        if d >= today:
            continue
        for src in ("SMARD Tageswerte", "SMARD Tageswerte VM", "SMARD", "Energy-Charts"):
            x = days[d].get(src)
            if (d, src) in cover and any(cover[d, src].get(k, 0) < 22 for k in MUST):
                continue            # Tag unvollstaendig oder ein Kraftwerkstyp fehlt: naechste Quelle, sonst Luecke
            if x and x[0] > 0 and x[1] > 0:
                cap = cap_ws(d)
                ws = x[3].get("Wind", 0) + x[3].get("Solar", 0)
                cf = round(100 * ws / (cap * 24), 1) if cap else None   # Auslastung: MWh / (MW * 24 h)
                out.append((d, round(100 * x[1] / x[0], 1), round(100 * x[2] / x[0], 1), src, x[3], cf))
                break
    _DAILY.update(t=time.time(), days=out)
    return out


@router.get("/mix/lows")
def mix_lows(max_share: float = 20, mode: str = "ws", min_days: int = 3, start: str | None = None,
             end: str | None = None):
    """Zeitraeume mit min_days und mehr Tagen in Folge, an denen der Tagesanteil Wind+Solar (mode=ws) bzw. aller
    Erneuerbaren (mode=ren) hoechstens max_share % betrug, oder (mode=cf) Wind+Solar hoechstens max_share % ihrer
    installierten Leistung lieferten (Auslastung; ueber die Jahre vergleichbar)."""
    k = {"ren": 2, "cf": 5}.get(mode, 1)
    daily = [x for x in mix_daily() if x[k] is not None]
    if not daily and mode == "cf":
        raise HTTPException(404, "Für die Auslastung fehlen noch die Leistungsdaten (installierte Leistung).")
    runs, cur = [], []
    for row in daily:
        low = row[k] <= max_share
        if low and cur and (row[0] - cur[-1][0]).days == 1:
            cur.append(row)
        else:
            if len(cur) >= min_days:
                runs.append(cur)
            cur = [row] if low else []
    if len(cur) >= min_days:
        runs.append(cur)
    last = daily[-1][0] if daily else None
    res = []
    for r in runs:
        cats = {}
        for x in r:
            for c, v in x[4].items():
                cats[c] = cats.get(c, 0) + v
        fossil = sum(cats.get(c, 0) for c in FOSSIL)
        co2 = {c: round(cats.get(c, 0) * next(m[3] for m in MIX if m[0] == c) / 1000) for c in FOSSIL}   # MWh*g/kWh/1000 = t
        res.append({"from": r[0][0].isoformat(), "to": r[-1][0].isoformat(), "days": len(r),
                    "avg": round(sum(x[k] for x in r) / len(r), 1), "min": min(x[k] for x in r),
                    "shares": [x[k] for x in r], "open": r[-1][0] == last,
                    "gen_gwh": round(sum(cats.values()) / 1000), "fossil_gwh": round(fossil / 1000),
                    "nuclear_gwh": round(cats.get("Kernkraft", 0) / 1000),
                    "co2_t": co2, "co2_sum_t": sum(co2.values()), "nuclear_alt_t": round(fossil * NUCLEAR_LC / 1000),
                    "g_kwh": round(co2_g_kwh(cats) or 0)})
    if start or end:
        # nur der gewaehlte Zeitraum [start, end): Flauten, die ihn beruehren (in voller Laenge), Tageszahlen nur darin
        a0 = start or "0000-01-01"
        b0 = end or "9999-12-31"
        res = [r for r in res if r["to"] >= a0 and r["from"] < b0]
        daily = [x for x in daily if a0 <= x[0].isoformat() < b0]
        last = daily[-1][0] if daily else None
    srcs = {}
    for row in daily:
        srcs[row[3]] = srcs.get(row[3], 0) + 1
    return {"max_share": max_share, "mode": mode, "min_days": min_days, "runs": res, "start": start, "end": end,
            "first": daily[0][0].isoformat() if daily else None, "last": last.isoformat() if last else None,
            "n_days": len(daily), "low_days": sum(1 for x in daily if x[k] <= max_share), "sources": srcs,
            "lowest_day": min(({"day": x[0].isoformat(), "share": x[k]} for x in daily), key=lambda y: y["share"], default=None)}


@router.get("/mix/days")
def mix_days(start: str, end: str):
    """Tageswerte Strommix Deutschland im Zeitraum [start, end): Anteil Wind+Solar, alle EE, Auslastung, CO2 g/kWh."""
    out = []
    for x in mix_daily():
        d = x[0].isoformat()
        if start <= d < end:
            tot = sum(x[4].values()) or 0
            out.append({"day": d, "ws": x[1], "ren": x[2], "cf": x[5], "g_kwh": round(co2_g_kwh(x[4]) or 0),
                        "wind": round(100 * x[4].get("Wind", 0) / tot, 1) if tot else None,
                        "solar": round(100 * x[4].get("Solar", 0) / tot, 1) if tot else None,
                        "gwh": round(sum(x[4].values()) / 1000, 1)})
    return {"start": start, "end": end, "days": out}


EU_NAMES = {"de": "Deutschland", "fr": "Frankreich", "pl": "Polen", "cz": "Tschechien", "at": "Österreich",
            "nl": "Niederlande", "be": "Belgien", "dk": "Dänemark", "se": "Schweden", "it": "Italien", "es": "Spanien",
            "ch": "Schweiz", "no": "Norwegen", "lu": "Luxemburg",
            "eu": "EU gesamt"}


def eu_days(a: date, b: date):
    """Strommix je Land und Tag [a, b] -> {(land, "JJJJ-MM-TT"): {kategorie: MWh}}; Archiv hat Vorrang vor VictoriaMetrics."""
    t0 = datetime(a.year, a.month, a.day, tzinfo=TZ).timestamp()
    t1 = datetime(b.year, b.month, b.day, tzinfo=TZ).timestamp() + 86400
    r = requests.get(f"{VM}/api/v1/export", timeout=60, params={
        "match[]": '{__name__=~"eu_mix_.*"}', "start": int(t0) - 3600, "end": int(t1) - 3600})
    r.raise_for_status()
    byday = {}
    for cc, d, key, v in archive_rows("SELECT cc, day, key, mwh FROM day WHERE cc<>'de' AND day BETWEEN ? AND ?",
                                      (a.isoformat(), b.isoformat())):
        m = _cat(key, 4)
        if m and v > 0:
            x = byday.setdefault((cc, d), {"_a": 1})
            x[m[0]] = x.get(m[0], 0) + v
    for line in r.text.splitlines():
        if not line.strip():
            continue
        ser = json.loads(line)
        cc, key = ser["metric"]["__name__"][len("eu_mix_"):].split("_", 1)
        m = _cat(key, 4)
        if not m:
            continue
        for ts, v in zip(ser["timestamps"], ser["values"]):
            d = datetime.fromtimestamp(ts / 1000 + 7200, TZ).date().isoformat()
            x = byday.setdefault((cc, d), {})
            if "_a" not in x and v > 0:
                x[m[0]] = x.get(m[0], 0) + v
    for x in byday.values():
        x.pop("_a", None)
    return byday


@router.get("/mix/eu")
def mix_eu(start: str, end: str):
    """CO2-Intensitaet (direkt, g/kWh) des Strommixes je Land im Zeitraum [start, end] (Tage, beide inklusive).
    Laender aus eu_mix_* (Energy-Charts/ENTSO-E), Deutschland aus denselben Tageswerten wie die Dunkelflauten."""
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    byday = eu_days(a, b)
    per, days = {}, {}
    for (cc, d), cats in byday.items():
        for c, v in cats.items():
            per.setdefault(cc, {})[c] = per.setdefault(cc, {}).get(c, 0) + v
        days.setdefault(cc, set()).add(d)
    want = (b - a).days + 1
    de, de_days = {}, set()
    for x in mix_daily():
        if a <= x[0] <= b:
            de_days.add(x[0])
            for c, v in x[4].items():
                de[c] = de.get(c, 0) + v
    if de:
        per["de"], days["de"] = de, de_days
    rows = []
    for cc, cats in per.items():
        tot, g = sum(cats.values()), co2_g_kwh(cats)
        if not tot or g is None:            # nur Pumpspeicher gemeldet: kein sinnvoller Strommix
            continue
        rows.append({"cc": cc, "name": EU_NAMES.get(cc, cc.upper()), "g_kwh": round(g),
                     "ws": round(100 * (cats.get("Wind", 0) + cats.get("Solar", 0)) / tot, 1),
                     "nuclear": round(100 * cats.get("Kernkraft", 0) / tot, 1),
                     "fossil": round(100 * sum(cats.get(c, 0) for c in FOSSIL) / tot, 1),
                     "complete": len(days.get(cc, ())) >= want})
    rows.sort(key=lambda x: x["g_kwh"])
    return {"start": start, "end": end, "rows": rows}


ENERGY_KEYS = ["pv_energy_today", "load_energy_today", "import_today", "export_today",
               "bat_charge_today", "bat_discharge_today", "inverter_loss_today"]


_DAYS = {}        # Datum -> (Tageszaehler, vollstaendig, Abrufzeit) abgeschlossener Tage


def day_range(first: date, last: date):
    """Tageszaehler des Wechselrichters je Kalendertag (Maximum des Tageszaehlers kurz vor Mitternacht).
    EINE Abfrage fuer den ganzen Zeitraum; der laufende Tag kommt als Einzelabfrage dazu. -> {date: {key: kWh}}"""
    names = "{__name__=~\"deye_(" + "|".join(ENERGY_KEYS) + ")\"}"
    out = {}
    today = datetime.now(TZ).date()
    # Abgeschlossene Tage aendern sich nicht mehr: im Speicher halten, VM nur fuer fehlende Tage fragen
    final = today - timedelta(days=2)
    past = [first + timedelta(days=i) for i in range((min(last, final) - first).days + 1)] if first <= final else []
    now = time.time()
    miss = [d for d in past if d not in _DAYS or (not _DAYS[d][1] and now - _DAYS[d][2] > 3600)]
    for d in past:
        if d in _DAYS and _DAYS[d][0]:
            out[d] = dict(_DAYS[d][0])
    q0 = miss[0] if miss else max(first, final + timedelta(days=1))
    s = datetime(q0.year, q0.month, q0.day, tzinfo=TZ).timestamp() + 86400 - 60
    e = min(datetime(last.year, last.month, last.day, tzinfo=TZ).timestamp() + 86400 - 60, time.time())
    if s <= e:
        r = requests.get(f"{VM}/api/v1/query_range", timeout=30, params={
            "query": f"max_over_time({names}[86100s])", "start": int(s), "end": int(e), "step": "86400s",
            "nocache": 1})     # nocache: Zeitpunkte nicht auf UTC-Tage runden
        r.raise_for_status()
        for ser in r.json()["data"]["result"]:
            k = ser["metric"]["__name__"][5:]
            for t, v in ser["values"]:
                d = datetime.fromtimestamp(float(t) - 7200, TZ).date()   # -2 h: robust bei Sommerzeit
                out.setdefault(d, {})[k] = float(v)
        for d in miss:
            v = dict(out.get(d, {}))
            # nur vollstaendige Tage dauerhaft; unvollstaendige (Datenluecke, Zeitumstellung) nach 1 h neu fragen
            dst = datetime(d.year, d.month, d.day, tzinfo=TZ).utcoffset() != (datetime(d.year, d.month, d.day, tzinfo=TZ) + timedelta(days=1)).utcoffset()
            _DAYS[d] = (v, "pv_energy_today" in v and "load_energy_today" in v and not dst, now)
    if first <= today <= last:
        st = datetime(today.year, today.month, today.day, tzinfo=TZ).timestamp()
        span = max(60, int(time.time() - st - 300))
        for ser in vm_instant(f"max_over_time({names}[{span}s])"):
            out.setdefault(today, {})[ser["metric"]["__name__"][5:]] = float(ser["value"][1])
    return out


def money(t):
    """Geld eines Tages aus Tageszaehlern: Netzkosten, Ersparnis durch Solar+Akku, Einspeiseverguetung."""
    fx = fixed_ct() / 100
    imp, load, exp = t.get("import_today", 0), t.get("load_energy_today", 0), t.get("export_today", 0)
    self_kwh = max(0.0, load - imp)
    return {"grid_eur": round(imp * fx + fixed_day_eur(), 2), "saved_eur": round(self_kwh * fx, 2),
            "feed_eur": round(exp * feed_in_ct() / 100, 2), "self_kwh": round(self_kwh, 2),
            "without_pv_eur": round(load * fx + fixed_day_eur(), 2)}


def _sun_el(t, lat=52.7265, lon=13.6394):
    """Sonnenhoehe in Grad (NOAA-Naeherung, ca. 1 Grad genau)."""
    import math
    r = math.pi / 180
    n = t.timestamp() / 86400 + 2440587.5 - 2451545
    L = (280.46 + 0.9856474 * n) % 360
    g = ((357.528 + 0.9856003 * n) % 360) * r
    lam = (L + 1.915 * math.sin(g) + 0.02 * math.sin(2 * g)) * r
    eps = (23.439 - 4e-7 * n) * r
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    dec = math.asin(math.sin(eps) * math.sin(lam))
    gmst = (280.46061837 + 360.98564736629 * n) % 360
    ha = (gmst + lon) * r - ra
    return math.asin(math.sin(lat * r) * math.sin(dec) + math.cos(lat * r) * math.cos(dec) * math.cos(ha)) / r


def money_outlook(t, soc, cap_kwh, min_soc):
    """Hochrechnung bis Mitternacht: Ersparnis bisher + was heute noch moeglich ist.
    PV-Rest = Tagesmenge laut Ertragsmodell (Monatswert / Tage) x Anteil der Sonnenbahn (sin Hoehe), der noch kommt.
    Verbrauch-Rest = bisheriger Durchschnitt heute x verbleibende Stunden. Akku = nutzbarer Inhalt ueber Mindest-SOC."""
    import calendar, math
    now = datetime.now(TZ)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    step = timedelta(minutes=10)
    w_all = w_rest = 0.0
    tt = midnight
    while tt < midnight + timedelta(days=1):
        w = max(0.0, math.sin(_sun_el(tt) * math.pi / 180))
        w_all += w
        if tt >= now:
            w_rest += w
        tt += step
    c = cfg()
    day_kwh = c["plant"]["pv_monthly_kwh"][now.month - 1] / calendar.monthrange(now.year, now.month)[1]
    pv_rest = day_kwh * (w_rest / w_all if w_all else 0)
    h_done = max(0.5, (now - midnight).total_seconds() / 3600)
    h_rest = 24 - (now - midnight).total_seconds() / 3600
    load_rest = t.get("load_energy_today", 0) / h_done * h_rest
    bat = max(0.0, (soc or 0) - min_soc) / 100 * cap_kwh
    self_rest = min(load_rest, pv_rest + bat)
    fx = fixed_ct() / 100
    now_m = money(t)
    return {"saved_so_far_eur": now_m["saved_eur"], "saved_rest_eur": round(self_rest * fx, 2),
            "saved_day_eur": round(now_m["saved_eur"] + self_rest * fx, 2),
            "pv_rest_kwh": round(pv_rest, 1), "load_rest_kwh": round(load_rest, 1), "bat_kwh": round(bat, 1),
            "grid_rest_kwh": round(max(0.0, load_rest - pv_rest - bat), 1),
            "sun_left": w_rest > 0}


@router.get("/days")
def days(start: str | None = None, end: str | None = None):
    """Tageswerte (kWh und Euro) fuer einen Zeitraum, hoechstens 62 Tage."""
    e = date.fromisoformat(end) if end else datetime.now(TZ).date()
    s = date.fromisoformat(start) if start else e - timedelta(days=6)
    if (e - s).days > 62:
        s = e - timedelta(days=62)
    return [{"day": d.isoformat(), **{k: round(v, 2) for k, v in t.items()}, **money(t)}
            for d, t in sorted(day_range(s, e).items())]


@router.get("/compare")
def compare(days_back: int = 7):
    """Festpreis gegen dynamisch (Was-waere-wenn) fuer die letzten Tage mit eigenem Netzbezug."""
    today = datetime.now(TZ).date()
    rows = []
    for i in range(min(days_back, 31), -1, -1):
        p = prices((today - timedelta(days=i)).isoformat())
        if p.get("mine") and p["mine"]["kwh"] > 0.05:
            rows.append({"day": p["day"], **p["mine"], "dyn_avg": p.get("stats", {}).get("dyn_avg")})
    won = sum(1 for r in rows if r["dyn_eur"] < r["fixed_eur"])
    return {"rows": rows, "dyn_cheaper_days": won, "n": len(rows),
            "fixed_sum": round(sum(r["fixed_eur"] for r in rows), 2),
            "dyn_sum": round(sum(r["dyn_eur"] for r in rows), 2)}


@router.get("/year")
def year():
    """Erstes Betriebsjahr: Ist-Werte bis heute + Prognose fuer den Rest aus dem Ertragsmodell."""
    c = cfg()
    start = date.fromisoformat(str(c["plant"]["commissioned"]))
    today = datetime.now(TZ).date()
    end = date(start.year + 1, start.month, start.day)
    monthly = c["plant"]["pv_monthly_kwh"]          # Modell je Monat (Jan..Dez), ganze Anlage
    # Ist: Summe der Tageszaehler (eine Abfrage fuer das ganze Jahr)
    ist = {"pv": 0.0, "import": 0.0, "export": 0.0, "load": 0.0, "days": 0}
    for t in day_range(start, min(today, end)).values():
        ist["pv"] += t.get("pv_energy_today", 0)
        ist["import"] += t.get("import_today", 0)
        ist["export"] += t.get("export_today", 0)
        ist["load"] += t.get("load_energy_today", 0)
        ist["days"] += 1
    # Rest: Modell anteilig je Tag
    rest_pv = 0.0
    d = max(today + timedelta(days=1), start)
    while d < end:
        m = monthly[d.month - 1]
        dim = (date(d.year + (d.month == 12), d.month % 12 + 1, 1) - timedelta(days=1)).day
        rest_pv += m / dim
        d += timedelta(days=1)
    share_self = c["plant"].get("self_use_share", 0.55)   # Annahme fuer die Zukunft, bis Ist-Daten reichen
    if ist["pv"] > 50:
        share_self = max(0.0, min(1.0, 1 - ist["export"] / ist["pv"]))
    pv_year = ist["pv"] + rest_pv
    exp_year = ist["export"] + rest_pv * (1 - share_self)
    self_year = (ist["pv"] - ist["export"]) + rest_pv * share_self
    fx = fixed_ct() / 100
    return {"from": start.isoformat(), "to": end.isoformat(), "ist": {k: round(v, 1) for k, v in ist.items()},
            "forecast": {"pv_kwh": round(pv_year), "export_kwh": round(exp_year), "self_kwh": round(self_year),
                         "feed_eur": round(exp_year * feed_in_ct() / 100), "saved_eur": round(self_year * fx),
                         "self_share": round(100 * share_self)},
            "feed_in_ct": feed_in_ct(), "fixed_ct": fixed_ct(), "model_kwh": round(sum(monthly)),
            "eeg_until": (end.replace(year=start.year + 20)).isoformat()}


# ---------------------------------------------------------------- Wetter (DWD ueber Bright Sky)
# Amtliche DWD-Daten (MOSMIX-Vorhersage, Stationsmessungen), aufbereitet von api.brightsky.dev.
# Ein Abruf je 15 min reicht und schont Pi und Dienst.
BRIGHTSKY = "https://api.brightsky.dev"
_wx = {"t": 0, "data": None}
WX_TEXT = {
    "clear-day": "klar", "clear-night": "klar", "partly-cloudy-day": "wolkig", "partly-cloudy-night": "wolkig",
    "cloudy": "bedeckt", "fog": "Nebel", "wind": "windig", "rain": "Regen", "sleet": "Schneeregen",
    "snow": "Schnee", "hail": "Hagel", "thunderstorm": "Gewitter", "dry": "trocken",
}


def _day_summary(hours):
    if not hours:
        return None
    temps = [h["temperature"] for h in hours if h.get("temperature") is not None]
    rain = sum(h.get("precipitation") or 0 for h in hours)
    sun = sum(h.get("sunshine") or 0 for h in hours) / 60
    clouds = [h["cloud_cover"] for h in hours if h.get("cloud_cover") is not None]
    # Tageswetter = haeufigstes Symbol tagsueber (8-18 Uhr), Niederschlag hat Vorrang
    day = [h for h in hours if 8 <= int(h["timestamp"][11:13]) <= 18] or hours
    icons = [h.get("icon") for h in day if h.get("icon")]
    wet = [i for i in icons if i in ("rain", "sleet", "snow", "hail", "thunderstorm")]
    icon = max(set(wet), key=wet.count) if len(wet) >= 2 else (max(set(icons), key=icons.count) if icons else None)
    return {
        "min": min(temps) if temps else None, "max": max(temps) if temps else None,
        "rain_mm": round(rain, 1), "sun_h": round(sun, 1),
        "clouds": round(sum(clouds) / len(clouds)) if clouds else None,
        "icon": icon, "text": WX_TEXT.get(icon, icon or ""),
        "rain_prob": max((h["precipitation_probability"] for h in hours if h.get("precipitation_probability") is not None), default=None),
    }


def _fetch_weather():
    c = cfg().get("weather", {})
    lat, lon = c.get("lat", 52.7265), c.get("lon", 13.6394)
    today = datetime.now(TZ).date()
    cur = requests.get(f"{BRIGHTSKY}/current_weather", timeout=15,
                       params={"lat": lat, "lon": lon, "tz": "Europe/Berlin"}).json().get("weather", {})
    hrs = requests.get(f"{BRIGHTSKY}/weather", timeout=15,
                       params={"lat": lat, "lon": lon, "tz": "Europe/Berlin", "date": today.isoformat(),
                               "last_date": (today + timedelta(days=2)).isoformat()}).json().get("weather", [])
    t0, t1 = today.isoformat(), (today + timedelta(days=1)).isoformat()
    h_today = [h for h in hrs if h["timestamp"].startswith(t0)]
    h_tom = [h for h in hrs if h["timestamp"].startswith(t1)]
    keep = ("timestamp", "temperature", "precipitation", "precipitation_probability", "cloud_cover", "sunshine", "icon", "condition")
    return {
        "now": {
            "t": cur.get("timestamp"), "temp": cur.get("temperature"), "icon": cur.get("icon"),
            "text": WX_TEXT.get(cur.get("icon"), cur.get("condition") or ""), "clouds": cur.get("cloud_cover"),
            "rain_1h": cur.get("precipitation_60"), "wind": cur.get("wind_speed_10"), "gust": cur.get("wind_gust_speed_10"),
            "humidity": cur.get("relative_humidity"), "pressure": cur.get("pressure_msl"),
        },
        "today": _day_summary(h_today),
        "tomorrow": _day_summary(h_tom),
        "hours": [{k: h.get(k) for k in keep} for h in h_today + h_tom[:12]],
        "source": "Deutscher Wetterdienst (über Bright Sky)",
        "fetched": int(time.time()),
    }


@router.get("/weather")
def weather():
    if _wx["data"] is None or time.time() - _wx["t"] > 900:
        try:
            _wx["data"], _wx["t"] = _fetch_weather(), time.time()
        except Exception as e:  # Netz weg: alten Stand liefern, sonst Fehler
            if _wx["data"] is None:
                raise HTTPException(503, f"Wetter nicht abrufbar: {e}")
            _wx["t"] = time.time() - 600  # in 5 min erneut versuchen
    return _wx["data"]


# ---------- Tagesrekorde (fuer Konfetti) und ISS-Bahndaten ----------
_rec = {"t": 0, "data": None}


REC_KEYS = (("pv", "Solar erzeugt"), ("self", "Solar selbst genutzt"), ("load", "Verbrauch"))


def _rec_vals(t):
    load, imp = t.get("load_energy_today", 0) or 0, t.get("import_today", 0) or 0
    return {"pv": t.get("pv_energy_today", 0) or 0, "self": max(0.0, load - imp), "load": load}


def _rec_best(rows):
    """Bester Tag je Wert in einem Zeitraum -> {key: {"kwh", "day"}}; leere Tage (WR aus) zaehlen nicht."""
    best = {}
    for d, t in rows.items():
        v = _rec_vals(t)
        for k, _ in REC_KEYS:
            if v[k] > 0 and (k not in best or v[k] > best[k]["kwh"]):
                best[k] = {"kwh": round(v[k], 2), "day": d.isoformat()}
    return best


@router.get("/records")
def records():
    """Bestwerte je Tag OHNE heute: laufender Monat, laufendes Jahr und letzte 365 Tage.
    Werte: Solar erzeugt, Solar selbst genutzt (Verbrauch - Netzbezug), Verbrauch. Cache 1 h, neu ab Mitternacht."""
    today = datetime.now(TZ).date()
    if _rec["data"] is None or time.time() - _rec["t"] > 3600 or _rec["data"].get("today") != today.isoformat():
        rows = {d: t for d, t in day_range(today - timedelta(days=365), today - timedelta(days=1)).items() if d < today}
        y_rows = {d: t for d, t in rows.items() if d.year == today.year}
        m_rows = {d: t for d, t in y_rows.items() if d.month == today.month}
        b365 = _rec_best(rows)
        _rec["data"] = {
            "today": today.isoformat(), "labels": dict(REC_KEYS),
            "month": {"days": len(m_rows), "best": _rec_best(m_rows)},
            "year": {"days": len(y_rows), "best": _rec_best(y_rows)},
            "all": {"days": len(rows), "best": b365},
            # alte Felder, falls noch ein alter Browser-Stand laeuft
            "days": len(rows), "pv_kwh": b365.get("pv", {}).get("kwh"), "self_kwh": b365.get("self", {}).get("kwh"),
        }
        _rec["t"] = time.time()
    return _rec["data"]


_iss = {"t": 0, "tle": None}


@router.get("/iss")
def iss():
    """Bahnelemente (TLE) der ISS von CelesTrak, hoechstens alle 12 h abgerufen; Rechnung im Browser."""
    if _iss["tle"] is None or time.time() - _iss["t"] > 43200:
        try:
            r = requests.get("https://celestrak.org/NORAD/elements/gp.php", params={"CATNR": 25544, "FORMAT": "TLE"}, timeout=15)
            r.raise_for_status()
            lines = [l.strip() for l in r.text.splitlines() if l.strip()]
            if len(lines) >= 3 and lines[1].startswith("1 ") and lines[2].startswith("2 "):
                _iss["tle"], _iss["t"] = lines[:3], time.time()
        except Exception:
            _iss["t"] = time.time() - 43200 + 1800   # in 30 min erneut versuchen
        if _iss["tle"] is None:
            raise HTTPException(503, "ISS-Bahndaten nicht abrufbar")
    return {"tle": _iss["tle"], "fetched": _iss["t"]}
