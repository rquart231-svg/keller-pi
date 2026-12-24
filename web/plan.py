"""Box "Heute-Plan" (Startseite) und Jahres-Rueckblick des Schatten-Optimierers. Rein fiktiv, schreibt nichts an den WR.

Quellen (nur oeffentlich/amtlich):
- Boersenpreis Day-Ahead DE-LU je 15 min: Energy-Charts (Fraunhofer ISE), Rueckfall: eigener Speicher (VictoriaMetrics)
- PV-Prognose: Globalstrahlung DWD ICON ueber Open-Meteo (je 15 min), Archiv frueherer Prognosen: Open-Meteo Previous Runs
- Verbrauch: eigene Messung (Mittel der letzten 28 Tage je Viertelstunde), sonst Monatswerte aus config/app.yaml
- Endpreis 16321: energy.dyn_end (Netzentgelt E.DIS, Umlagen, Konzessionsabgabe, Stromsteuer, MwSt)
"""
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta

import requests
from fastapi import APIRouter, HTTPException

import energy
from energy import TZ, cfg, dyn_end, fixed_ct, vm_range, one
from plan_core import Battery, Inputs, de, execute, explain, optimise, reserve_recommendation, terminal_value

router = APIRouter(prefix="/api/plan")
DATA = os.environ.get("PLAN_DATA", "/app/data")   # Volume ./data/web, überlebt Rebuilds
YEAR_FILE = os.path.join(DATA, "plan_year.json")
LAT, LON = 52.7265, 13.6394
DEFAULT_SHAPE = [  # Anteil am Tagesverbrauch je Stunde (Haushalt, Abendspitze), Summe 1
    .030, .026, .024, .023, .023, .026, .036, .045, .044, .040, .039, .040,
    .041, .040, .040, .043, .050, .060, .066, .065, .060, .054, .045, .038]


def pcfg():
    return cfg().get("plan") or {}


def battery():
    c, b = pcfg(), cfg()["battery"]
    return Battery(cap_kwh=b["capacity_kwh"], eta=c.get("eta", 0.95), p_max_kw=c.get("p_max_kw", 10),
                   wear_ct=c.get("wear_ct", 3.0), high_soc=c.get("high_soc", 80.0),
                   high_ct_h=c.get("high_soc_ct_kwh_h", 0.1))


def reserve_for(month):
    return pcfg().get("reserve_monthly_pct", [70, 70, 50, 35, 20, 20, 20, 20, 35, 50, 70, 70])[month - 1]


# --------------------------------------------------------------------------- Daten
def spot_slots(start, end, throttle=False):
    """Boersenpreis ct/kWh je Viertelstunde {slot_ts: ct}.
    Zuerst aus dem eigenen Speicher (VictoriaMetrics, 28-Tage-Stuecke wegen 30.000-Punkte-Limit, Stundenwerte
    auf 4 Viertelstunden verteilt), Luecken danach von Energy-Charts (max. 2 Abrufe/min -> throttle)."""
    out, a = {}, int(start) // 900 * 900
    while a < end:
        b = min(int(end), a + 28 * 86400)
        out.update(_vm_chunk(a, b))
        want = range(a, b, 900)
        if sum(1 for t in want if t in out) < len(want):
            for t, v in _ec_chunk(a, b, throttle).items():
                out.setdefault(t, v)
        a = b
    return {t: v for t, v in out.items() if start <= t < end}


def _vm_chunk(start, end):
    out = {}
    try:
        res = vm_range(f"last_over_time(({energy.VIRTUAL['price']})[1h])", start, end - 1, 900)      # genau auf den Viertelstunden, s. energy.day_slots
        for s in res[:1]:
            for t, v in s["values"]:
                out[int(float(t))] = float(v)
    except Exception:
        pass
    return out


_ec_last = {"t": 0.0}


def _ec_chunk(start, end, throttle):
    out = {}
    for attempt in range(3):
        if throttle:
            time.sleep(max(0.0, 31 - (time.time() - _ec_last["t"])))
        _ec_last["t"] = time.time()
        try:
            r = requests.get("https://api.energy-charts.info/price", timeout=60, params={
                "bzn": "DE-LU", "start": datetime.fromtimestamp(start, TZ).isoformat(timespec="minutes"),
                "end": datetime.fromtimestamp(end, TZ).isoformat(timespec="minutes")})
            r.raise_for_status()
            j = r.json()
            ts, pr = j.get("unix_seconds", []), j.get("price", [])
            for k, (t, p) in enumerate(zip(ts, pr)):
                if p is None:
                    continue
                step = (ts[k + 1] - t) if k + 1 < len(ts) else 900
                for q in range(0, max(900, min(step, 3600)), 900):
                    out[int(t + q)] = p / 10
            return out
        except Exception:
            if not throttle:
                return out
    return out


def pv_kwh_from_ghi(ghi_wm2, month):
    """kWh je Viertelstunde aus Globalstrahlung. Daecher nur 5-6,5 Grad geneigt -> geneigt ~ horizontal.
    Dach 1 (Carport) mit Reihenverschattung je Monat, Systemfaktor pr."""
    c, pl = pcfg(), cfg()["plant"]["strings"]
    shade = c.get("shade_dach1", [.22, .12, .06, .03, .02, .02, .02, .03, .05, .10, .18, .22])[month - 1]
    kwp = pl["pv1"]["kwp"] * (1 - shade) + pl["pv2"]["kwp"]
    return max(0.0, ghi_wm2) / 1000 * kwp * c.get("pr", 0.85) * 0.25


def pv_forecast_slots():
    """PV-Prognose kWh je Viertelstunde (DWD ICON ueber Open-Meteo), gestern bis +2 Tage."""
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=30, params={
        "latitude": LAT, "longitude": LON, "minutely_15": "shortwave_radiation", "models": "icon_seamless",
        "past_days": 1, "forecast_days": 3, "timeformat": "unixtime", "timezone": "GMT"})
    r.raise_for_status()
    m = r.json()["minutely_15"]
    out = {}
    for t, g in zip(m["time"], m["shortwave_radiation"]):
        if g is not None:
            s = int(t) - 900  # Wert = Mittel der vorangehenden 15 min
            out[s] = pv_kwh_from_ghi(g, datetime.fromtimestamp(s, TZ).month)
    return out


def load_profile():
    """Verbrauch kWh je Viertelstunde des Tages (96 Werte) aus den letzten 28 Tagen. None bei < 3 Tagen Daten."""
    end = time.time()
    try:
        res = vm_range("avg_over_time(deye_load_power[15m])", end - 28 * 86400, end, 900)
    except Exception:
        return None, 0
    sums, cnt = [0.0] * 96, [0] * 96
    days = set()
    for s in res[:1]:
        for t, v in s["values"]:
            d = datetime.fromtimestamp(float(t) - 900, TZ)
            k = d.hour * 4 + d.minute // 15
            sums[k] += float(v) / 1000 * 0.25
            cnt[k] += 1
            days.add(d.date())
    if min(cnt) < 3:
        return None, len(days)
    return [sums[k] / cnt[k] for k in range(96)], len(days)


def synthetic_profile(day_kwh):
    return [day_kwh * DEFAULT_SHAPE[k // 4] / 4 for k in range(96)]


def month_day_kwh(month, year):
    import calendar
    m = pcfg().get("load_monthly_kwh", [424, 464, 461, 436, 452, 586, 695, 680, 485, 510, 446, 446])
    return m[month - 1] / calendar.monthrange(year, month)[1]


# --------------------------------------------------------------------------- Heute-Plan
_today = {"t": 0, "data": None}
_year_lock = threading.Lock()
_year_proc = {"p": None}


def _build_today():
    now = time.time()
    t0 = int(now // 900 * 900)
    today = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    end2 = (today + timedelta(days=2)).timestamp()
    spot = spot_slots(t0, end2)
    if not spot:
        raise HTTPException(503, "Keine Börsenpreise verfügbar")
    t_end = max(spot) + 900                       # bis zum letzten bekannten Preis (morgen 24 Uhr ab ca. 13 Uhr)
    pvf = pv_forecast_slots()
    prof, ndays = load_profile()
    src_load = f"gemessen, Mittel aus {ndays} Tagen"
    if prof is None:
        prof = synthetic_profile(month_day_kwh(today.month, today.year))
        src_load = "Monatswert 2026 × typischer Tagesverlauf (noch zu wenig eigene Messtage)"
    pess = pcfg().get("pv_pessimism", 0.8)
    ts = [t for t in range(t0, int(t_end), 900) if t in spot]
    slot_k = lambda t: (lambda d: d.hour * 4 + d.minute // 15)(datetime.fromtimestamp(t, TZ))
    load = [prof[slot_k(t)] for t in ts]
    pv = [pvf.get(t, 0.0) * pess for t in ts]
    sp = [spot[t] for t in ts]
    buy = [dyn_end(p, t) for t, p in zip(ts, sp)]
    soc_real = one("last_over_time(deye_battery_soc[15m])") or 50.0
    res_pct = reserve_for(today.month)
    # Fiktive Welt: Dort wäre die Reserve immer gehalten worden. Startet der echte Akku darunter (am WR ist sie noch
    # nicht eingestellt), rechnen Plan und Vergleich ab der Reserve. Sonst würde Netzstrom nur die Reserve füllen,
    # die nie entladen werden darf, und der Plan könnte nie etwas sparen.
    soc = max(soc_real, res_pct)
    c = cfg()
    x = Inputs(t=ts, load=load, pv=pv, buy=buy, spot=sp, feed_ct=c["feed_in"]["ct_kwh"],
               export_cap_kwh=pcfg().get("export_cap_kw", 7.332) * 0.25, reserve_pct=res_pct, soc0_pct=soc,
               bat=battery())
    plan = optimise(x, 1)
    modes, tg = [p["mode"] for p in plan], [p["soc"] for p in plan]
    r_plan, r_auto = execute(x, modes, tg), execute(x, None)
    xf = Inputs(**{**x.__dict__, "buy": [fixed_ct()] * len(ts)})
    r_fix = execute(xf, None)
    term = terminal_value(x) / 100
    adj = lambda r: round(r["eur"] + r["wear_eur"] - (r["soc_end_pct"] - soc) / 100 * x.bat.cap_kwh * term, 2)
    tmr = (today + timedelta(days=1)).timestamp()
    pv_today = sum(v for t, v in pvf.items() if t0 <= t < tmr) * 1.0
    pv_tom = sum(v for t, v in pvf.items() if tmr <= t < tmr + 86400)
    peak = max(((v, t) for t, v in pvf.items() if tmr <= t < tmr + 86400), default=(0, None))
    rec, need = reserve_recommendation(pv_today + pv_tom, x.bat.cap_kwh, pcfg().get("e_not_kwh_day", 6.0))
    b = x.bat
    thr = b.wear_ct
    # BMS-Kalibrierung: 1x im Monat 100 %, bevorzugt mit Solar (fiktiv: nur Hinweis)
    try:
        mx = one("max_over_time(deye_battery_soc[31d])")
    except Exception:
        mx = None
    days_pv = {"heute": pv_today, "morgen": pv_tom}
    best_day = max(days_pv, key=days_pv.get)
    need_100 = max(0.0, (100 - soc) / 100 * b.cap_kwh)
    calib = {"due": mx is not None and mx < 99, "max31": mx,
             "text": (f"BMS-Kalibrierung fällig (höchster Stand der letzten 31 Tage {mx:.0f} %). "
                      + (f"{best_day.capitalize()} reicht die Sonne ({days_pv[best_day]:.1f} kWh) für die fehlenden "
                         f"{need_100:.1f} kWh." if days_pv[best_day] * 0.8 > need_100 + 0.5 * sum(load[:96]) else
                         "Im Dezember reicht Solar kaum: in den billigsten Nachtstunden auf 100 % laden.")
                      if mx is not None and mx < 99 else "BMS-Kalibrierung: 100 % in den letzten 31 Tagen erreicht.")}
    return {
        "generated": int(now), "until": int(t_end), "soc_now": soc_real, "soc_start": soc,
        "blocks": explain(x, plan, TZ, now),
        "series": [{"t": t, "buy": round(buy[i], 2), "spot": round(sp[i], 2), "pv": round(pv[i], 3),
                    "load": round(load[i], 3), "soc": plan[i]["soc"], "mode": plan[i]["mode"]}
                   for i, t in enumerate(ts)],
        "cost": {"plan": adj(r_plan), "dyn_auto": adj(r_auto), "fixed": adj(r_fix),
                 "grid_charge_kwh": round(r_plan["grid_charge_kwh"], 1)},
        "pv": {"today_rest_kwh": round(pv_today, 1), "tomorrow_kwh": round(pv_tom, 1),
               "tomorrow_peak": peak[1], "pessimism": pess},
        "load": {"source": src_load, "day_kwh": round(sum(prof), 1)},
        "rules": [de(r) for r in [
            f"Netzladen nur, wenn der spätere Preis höher ist als Ladepreis ÷ {b.eta * b.eta:.2f} + {thr:.0f} ct "
            f"(Verluste hin und zurück {100 - b.eta * b.eta * 100:.0f} %, Verschleiß {thr:.0f} ct/kWh).",
            f"Nie unter die Notstromreserve von {res_pct:.0f} % (Monatswert), Akku speist nie ins Netz.",
            f"PV-Prognose wird vorsichtig mit {pess * 100:.0f} % angesetzt.",
            "Nachkauf nur so viel, wie bis zum nächsten günstigeren Fenster gebraucht wird.",
            f"Über {b.high_soc:.0f} % nur, wenn es sich lohnt: hoher Ladestand lässt LFP schneller altern "
            f"(angesetzt {b.high_ct_h:.1f} ct je kWh und Stunde).",
            "Bei negativem Börsenpreis Platz im Akku schaffen. Dann gibt es keine Einspeisevergütung.",
            "Plan alle 15 min neu mit echtem Akkustand. Morgen ist erst ab ca. 13 Uhr bekannt.",
        ]],
        "calib": {**calib, "text": de(calib["text"])},
        "reserve": {"setting_pct": res_pct, "recommended_pct": rec, "need_kwh": round(need, 1),
                    "why": de(f"Für 2 Tage Stromausfall braucht das Haus ca. {2 * pcfg().get('e_not_kwh_day', 6.0):.0f} kWh "
                            f"(inkl. 1,6 kWh/Tag Eigenbedarf WR). Davon kommen vorsichtig gerechnet "
                            f"{(pv_today + pv_tom) * 0.5:.1f} kWh von der Sonne. Dazu 10 % Abschaltgrenze → {rec:.0f} %.")},
        "sources": "Börse: Energy-Charts · Wetter: DWD ICON (Open-Meteo) · Endpreis 16321",
    }


@router.get("/today")
def today():
    if _today["data"] is None or time.time() - _today["t"] > 900:
        try:
            _today["data"], _today["t"] = _build_today(), time.time()
        except HTTPException:
            raise
        except Exception as e:
            if _today["data"] is None:
                raise HTTPException(503, f"Plan nicht berechenbar: {e}")
            _today["t"] = time.time() - 600
    return _today["data"]


# --------------------------------------------------------------------------- Jahres-Rueckblick
@router.get("/year")
def year(start: bool = False):
    """Ergebnis des Rueckblicks (12 volle Monate). Rechnet einmal im Hintergrund (nice 19), Ergebnis in Datei.
    Hoechstens ein Rechenprozess gleichzeitig (Lock + laufender Prozess wird geprueft)."""
    with _year_lock:
        return _year(start)


def _year(start):
    p = _year_proc["p"]
    if p is not None and p.poll() is None:
        return {"status": "running"}
    if os.path.exists(YEAR_FILE):
        with open(YEAR_FILE) as f:
            d = json.load(f)
        if d.get("status") == "running" and (_year_proc["p"] is None or time.time() - d.get("started", 0) > 3 * 3600):
            start = True                     # abgebrochen (Neustart des Containers o. ae.): neu rechnen
        elif not start:
            return d
    if start or not os.path.exists(YEAR_FILE):
        os.makedirs(DATA, exist_ok=True)
        with open(YEAR_FILE, "w") as f:
            json.dump({"status": "running", "started": time.time()}, f)
        _year_proc["p"] = subprocess.Popen(["nice", "-n", "19", sys.executable, "plan_backtest.py", YEAR_FILE],
                                           cwd=os.path.dirname(os.path.abspath(__file__)))
        return {"status": "running"}
    with open(YEAR_FILE) as f:
        return json.load(f)
