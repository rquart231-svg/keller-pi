"""Jahres-Rueckblick: Haette sich ein dynamischer Tarif mit klugem Speicher gelohnt? (laeuft als eigener Prozess)

Fuer jeden Tag der letzten 12 vollen Monate:
- 13:00 Uhr planen (dann sind die Boersenpreise fuer morgen bekannt), Horizont bis morgen 24 Uhr,
  nur mit damaligem Wissen: PV aus der Prognose vom Vortag (Open-Meteo Previous Runs, DWD ICON),
  Verbrauch = Tagesverlauf x Tagesmittel des VORMONATS (Nutzer-Regel).
- 24 h bis 13:00 am Folgetag mit den ECHTEN Werten fahren (PV aus gemessener Strahlung, Verbrauch des Monats).
- Akkustand wird von Tag zu Tag weitergereicht.
Szenarien: A Festpreis (heutiger Betrieb), B dynamisch ohne Steuerung, C dynamisch + Preisgrenze (wie evcc),
D dynamisch + Planer (damaliges Wissen), E dynamisch + Planer mit perfektem Vorwissen (Obergrenze).
Hinweis: Die Anlage laeuft erst seit 12/2026, PV und Verbrauch im Rueckblick sind modelliert.
"""
import json
import sys
import time
from datetime import datetime, timedelta

import requests

import plan as P
from energy import TZ, cfg, dyn_end, fixed_ct
from plan_core import Inputs, execute, optimise, price_limit_modes


def ghi_hourly(url, var, d0, d1):
    r = requests.get(url, timeout=120, params={
        "latitude": P.LAT, "longitude": P.LON, "hourly": var, "start_date": d0, "end_date": d1,
        "timeformat": "unixtime", "timezone": "GMT"})
    r.raise_for_status()
    h = r.json()["hourly"]
    out = {}
    for t, g in zip(h["time"], h[var]):
        if g is None:
            continue
        for q in range(4):                    # Stundenmittel der vorangehenden Stunde -> 4 Viertelstunden
            s = int(t) - 3600 + q * 900
            out[s] = P.pv_kwh_from_ghi(g, datetime.fromtimestamp(s, TZ).month)
    return out


def main(path):
    t_start = time.time()
    now = datetime.now(TZ)
    first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    begin = (first - timedelta(days=365)).replace(day=1)
    s0, s1 = int(begin.timestamp()), int(first.timestamp())
    d0, d1 = begin.date().isoformat(), (first.date() - timedelta(days=1)).isoformat()

    spot = P.spot_slots(s0 - 86400, s1 + 2 * 86400, throttle=True)
    actual = ghi_hourly("https://historical-forecast-api.open-meteo.com/v1/forecast", "shortwave_radiation", d0, d1)
    note_fc = "PV-Prognose: Vortags-Prognose DWD ICON (Open-Meteo Previous Runs)"
    try:
        fc = ghi_hourly("https://previous-runs-api.open-meteo.com/v1/forecast", "shortwave_radiation_previous_day1", d0, d1)
        if len(fc) < 0.8 * len(actual):
            raise ValueError("zu wenig Prognosewerte")
    except Exception as e:
        fc, note_fc = actual, f"Kein Prognose-Archiv ({e}); Prognose = Ist, Szenario D damit zu optimistisch"

    prof, _ = P.load_profile()
    shape = [v / sum(prof) for v in prof] if prof else [P.DEFAULT_SHAPE[k // 4] / 4 for k in range(96)]
    c, pc = cfg(), P.pcfg()
    bat = P.battery()
    pess = pc.get("pv_pessimism", 0.8)
    limit = pc.get("price_limit_ct", 25.0)
    fx = fixed_ct()

    def load_at(t, forecast):
        d = datetime.fromtimestamp(t, TZ)
        if forecast:                                        # Vormonat
            pm = (d.replace(day=1) - timedelta(days=1))
            day_kwh = P.month_day_kwh(pm.month, pm.year)
        else:
            day_kwh = P.month_day_kwh(d.month, d.year)
        return day_kwh * shape[d.hour * 4 + d.minute // 15]

    names = ["A_fixed", "B_dyn", "C_limit", "D_plan", "E_perfect"]
    soc = {k: P.reserve_for(begin.month) for k in names}
    months = {}
    day = begin.replace(hour=13)
    days_done = 0
    skipped = []
    soc_start = dict(soc)
    while day.timestamp() < s1:
        p0 = int(day.timestamp())
        hz_end = int((day.replace(hour=0) + timedelta(days=2)).timestamp())
        ex_end = p0 + 86400
        ts = [t for t in range(p0, hz_end, 900) if t in spot]
        if len(ts) < 96:
            skipped.append(day.date().isoformat())
            day += timedelta(days=1)
            continue
        sp = [spot[t] for t in ts]
        buy = [dyn_end(v, t) for t, v in zip(ts, sp)]
        res = P.reserve_for(day.month)
        base = dict(t=ts, spot=sp, feed_ct=c["feed_in"]["ct_kwh"],
                    export_cap_kwh=pc.get("export_cap_kw", 7.332) * 0.25, reserve_pct=res, bat=bat)
        xf = Inputs(load=[load_at(t, True) for t in ts], pv=[fc.get(t, 0.0) * pess for t in ts], buy=buy,
                    soc0_pct=soc["D_plan"], **base)
        xa_full = Inputs(load=[load_at(t, False) for t in ts], pv=[actual.get(t, 0.0) for t in ts], buy=buy,
                         soc0_pct=soc["E_perfect"], **base)
        n = sum(1 for t in ts if t < ex_end)
        cut = lambda x, s, b=None: Inputs(t=x.t[:n], load=x.load[:n], pv=x.pv[:n], buy=(b or x.buy)[:n],
                                          spot=x.spot[:n], feed_ct=x.feed_ct, export_cap_kwh=x.export_cap_kwh,
                                          reserve_pct=x.reserve_pct, soc0_pct=s, bat=x.bat)
        pd = optimise(xf, 2)
        pe = optimise(xa_full, 2)
        cm, ct = price_limit_modes(Inputs(load=xf.load, pv=xf.pv, buy=buy, soc0_pct=soc["C_limit"], **base), limit)
        runs = {
            "A_fixed": execute(cut(xa_full, soc["A_fixed"], [fx] * len(ts)), None),
            "B_dyn": execute(cut(xa_full, soc["B_dyn"]), None),
            "C_limit": execute(cut(xa_full, soc["C_limit"]), cm[:n], ct[:n]),
            "D_plan": execute(cut(xa_full, soc["D_plan"]), [p["mode"] for p in pd][:n], [p["soc"] for p in pd][:n]),
            "E_perfect": execute(cut(xa_full, soc["E_perfect"]), [p["mode"] for p in pe][:n], [p["soc"] for p in pe][:n]),
        }
        mk = day.strftime("%Y-%m")
        m = months.setdefault(mk, {k: {"eur": 0.0, "import_kwh": 0.0, "grid_charge_kwh": 0.0} for k in names}
                              | {"load_kwh": 0.0, "pv_kwh": 0.0, "neg_slots": 0, "spot_avg": []})
        for k, r in runs.items():
            m[k]["eur"] += r["eur"] + r["wear_eur"]
            m[k]["import_kwh"] += r["import_kwh"]
            m[k]["grid_charge_kwh"] += r["grid_charge_kwh"]
            soc[k] = r["soc_end_pct"]
        m["load_kwh"] += sum(xa_full.load[:n])
        m["pv_kwh"] += sum(xa_full.pv[:n])
        m["neg_slots"] += sum(1 for v in sp[:n] if v < 0)
        m["spot_avg"].append(sum(sp[:n]) / n)
        days_done += 1
        day += timedelta(days=1)

    base_m = c["tariff"]["fixed"]["monthly_eur"]
    out_m, tot = [], {k: 0.0 for k in names}
    for mk in sorted(months):
        m = months[mk]
        row = {"month": mk, "load_kwh": round(m["load_kwh"]), "pv_kwh": round(m["pv_kwh"]),
               "neg_hours": m["neg_slots"] / 4, "spot_avg": round(sum(m["spot_avg"]) / len(m["spot_avg"]), 2)}
        for k in names:
            v = m[k]["eur"] + base_m           # Grundpreis bei beiden Tarifen gleich angesetzt (neutral)
            row[k] = round(v, 2)
            row[k + "_import"] = round(m[k]["import_kwh"])
            tot[k] += v
        row["D_grid_charge_kwh"] = round(m["D_plan"]["grid_charge_kwh"])
        out_m.append(row)
    # Akkustand am Ende fair bewerten (mehr Inhalt = weniger kuenftiger Bezug), wie im Heute-Plan
    val = sorted(dyn_end(v, t) for t, v in spot.items())[len(spot) // 2] * bat.eta / 100 if spot else 0.0
    for k in names:
        tot[k] -= (soc[k] - soc_start[k]) / 100 * bat.cap_kwh * val
    json.dump({"status": "done", "skipped_days": skipped, "computed": int(time.time()), "seconds": round(time.time() - t_start),
               "days": days_done, "from": d0, "to": d1, "months": out_m,
               "total": {k: round(v, 2) for k, v in tot.items()},
               "notes": [note_fc, "PV aus gemessener Globalstrahlung (Open-Meteo) mit Anlagenmodell, da Anlage erst seit 12/2026",
                         "Verbrauch: Monatswerte 2026 laut Nutzer, Tagesverlauf gemessen bzw. typisch",
                         f"Festpreis {fx} ct/kWh ganzjährig, Grundpreis bei beiden gleich ({base_m} €/Monat)",
                         f"Preisgrenze Szenario C: {limit} ct brutto, max. 80 %",
                         "Akkustand wird von Tag zu Tag weitergereicht"]}, open(path, "w"))


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as e:  # Fehler sichtbar machen statt ewig "running"
        json.dump({"status": "failed", "error": str(e)}, open(sys.argv[1], "w"))
        raise
