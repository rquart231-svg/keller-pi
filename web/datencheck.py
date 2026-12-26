"""Täglicher Datencheck: prüft die GESPEICHERTEN Werte des Vortags, damit falsche Daten nicht lange unbemerkt bleiben.

Läuft einmal am Tag ab 6 Uhr in der Web-App (nur lesend in VictoriaMetrics, keine Internet-Abrufe):
  1. Lücken:      fehlen Werte (Wechselrichter in 5-min-Schritten, Strommarkt in 15-min-Schritten)?
  2. Unmögliches: Werte außerhalb physikalischer Grenzen (Frequenz 49–51 Hz, negative Erzeugung ...)
  3. Sprünge:     Ladestand springt, Gesamtzähler läuft rückwärts oder viel zu schnell
  4. Hängt:       Wert ändert sich eine Stunde lang nicht, obwohl er es müsste
  5. Vergleich:   SMARD gegen Energy-Charts, Zähler gegen aufsummierte Leistung, Summe gegen Einzelwerte
Der Strommarkt wird einen Tag später geprüft (vorgestern), weil die Quellen ihre Werte noch nachbessern.

SMARD und Energy-Charts beziehen ihre Daten beide von den Netzbetreibern: Der Vergleich findet Fehler beim Abruf, bei
Einheiten und beim Speichern, aber keinen Fehler, den die Netzbetreiber selbst gemeldet haben.

Meldung: "rot" (unmöglich) sofort, "gelb" (auffällig) erst, wenn es an zwei Tagen in Folge vorkommt. Den Push schickt
der Host-Watchdog (ops/keller-watchdog.py, check_data). Er meldet auch, wenn der Check selbst nicht mehr läuft.
Anzeige: Reiter "Pi", Karte "Datencheck". Grenzwerte: Tabellen unten.
"""
import json
import os
import threading
import time
from datetime import date, datetime, timedelta

from fastapi import APIRouter

import energy
from energy import TZ

router = APIRouter(prefix="/api")
FILE = os.environ.get("DATENCHECK_FILE", "/app/data/datencheck.json")
HOUR = 6            # ab dieser Stunde (Ortszeit) den Vortag prüfen
KEEP_DAYS = 60
BACKFILL = 7        # beim ersten Lauf so viele Tage rückwirkend prüfen
EC, SM = "energy_charts_", "smard_"

# Lücken: Name, Metrik, Schrittweite in s, Markt?   Auffällig ab MAX_GAP_MIN am Stück oder unter MIN_COVER % Abdeckung
SERIES = [
    ("Netzfrequenz", "deye_grid_frequency", 300, False),
    ("Hausverbrauch", "deye_load_power", 300, False),
    ("Netzleistung", "deye_grid_power", 300, False),
    ("Ladestand", "deye_battery_soc", 300, False),
    ("Solarleistung", "deye_pv1_power", 300, False),
    ("Verbrauch Deutschland (Energy-Charts)", EC + "power_load", 900, True),
    ("Börsenpreis (Energy-Charts)", EC + "price_day_ahead", 900, True),
    ("Verbrauch Deutschland (SMARD)", SM + "load_total", 900, True),
    ("Börsenpreis (SMARD)", SM + "price_day_ahead_de_lu", 900, True),
    ("Grenzflüsse", "cbpf_flow_sum", 900, True),
] + [(f"{name} ({src})", m, 900, True) for name, a, b in (
    ("Solar Deutschland", "solar", "solar"), ("Wind an Land", "wind_onshore", "wind_onshore"),
    ("Wind auf See", "wind_offshore", "wind_offshore")) for src, m in (("Energy-Charts", EC + "power_" + a), ("SMARD", SM + "gen_" + b))] + [
    # Fehlt ein Kraftwerkstyp, stimmen Anteile und CO2 nicht mehr (24.12.2026). Kernkraft fehlt zu Recht.
    (f"{name} (SMARD)", SM + "gen_" + k, 900, True) for name, k in (("Braunkohle", "lignite"), ("Steinkohle", "hard_coal"),
    ("Gas", "gas"), ("Biomasse", "biomass"), ("Wasserkraft", "hydro"), ("Sonstige", "other_conventional"))]
MAX_GAP_MIN = 60
MIN_COVER = 90

# Grenzen: Name, Metrik, unten, oben, Einheit, Markt?, Netzwert? (bei Stromausfall 0, dann ist "zu klein" kein Fehler)
LIMITS = [
    ("Netzfrequenz", "deye_grid_frequency", 49, 51, "Hz", False, True),
    ("Spannung L1", "deye_grid_l1_voltage", 180, 270, "V", False, True),
    ("Spannung L2", "deye_grid_l2_voltage", 180, 270, "V", False, True),
    ("Spannung L3", "deye_grid_l3_voltage", 180, 270, "V", False, True),
    ("Ladestand", "deye_battery_soc", 0, 100, "%", False, False),
    ("Akku-Leistung", "deye_battery_power", -16000, 16000, "W", False, False),
    ("Akku-Spannung", "deye_battery_voltage", 40, 60, "V", False, False),
    ("Akku-Temperatur", "deye_battery_temp", -10, 60, "°C", False, False),
    ("Solarleistung Carport", "deye_pv1_power", 0, 10000, "W", False, False),
    ("Solarleistung Büro", "deye_pv2_power", 0, 5000, "W", False, False),
    ("Hausverbrauch", "deye_load_power", -200, 30000, "W", False, False),     # Hausanschluss 35 A = 24 kW
    ("Netzleistung", "deye_grid_power", -30000, 30000, "W", False, False),
    ("Verbrauch Deutschland", EC + "power_load", 25000, 95000, "MW", True, False),
    ("Solar Deutschland", EC + "power_solar", -50, 100000, "MW", True, False),
    ("Wind an Land", EC + "power_wind_onshore", -50, 75000, "MW", True, False),
    ("Wind auf See", EC + "power_wind_offshore", -50, 12000, "MW", True, False),
    ("Börsenpreis", EC + "price_day_ahead", -50, 400, "ct/kWh", True, False),  # EPEX-Grenzen -500 / 4000 €/MWh
    ("Grenzflüsse gesamt", "cbpf_flow_sum", -35000, 35000, "MW", True, False),
]

# Gesamtzähler (kWh): dürfen nie sinken und höchstens so viel am Tag zulegen
COUNTERS = [
    ("Zähler Solarertrag", "deye_pv_energy_total", 110),        # 12,2 kWp
    ("Zähler Verbrauch", "deye_load_energy_total", 300),
    ("Zähler Netzbezug", "deye_import_total", 300),
    ("Zähler Einspeisung", "deye_export_total", 110),
]

# Müssen sich innerhalb jeder Stunde ändern
MOVING = [("Netzfrequenz", "deye_grid_frequency"), ("Hausverbrauch", "deye_load_power")]
SOC_JUMP = 15       # Prozentpunkte in 10 min (mit 10 kW sind es höchstens 8)

# Vergleich zweier Quellen je Viertelstunde: Name, A, B, erlaubte mittlere Abweichung in % und absolut (der größere
# Wert gilt), Einheit
PAIRS = [
    ("Verbrauch Deutschland", EC + "power_load", SM + "load_total", 5, 500, "MW"),
    ("Solar Deutschland", EC + "power_solar", SM + "gen_solar", 10, 300, "MW"),
    ("Wind an Land", EC + "power_wind_onshore", SM + "gen_wind_onshore", 10, 500, "MW"),
    ("Wind auf See", EC + "power_wind_offshore", SM + "gen_wind_offshore", 10, 300, "MW"),
    ("Börsenpreis", EC + "price_day_ahead", SM + "price_day_ahead_de_lu", 0, 0.1, "ct/kWh"),
]
# Zähler gegen aufsummierte Leistung (kWh am Tag): Name, Zähler, Leistungen, erlaubt in %, erlaubt absolut
ENERGY = [
    ("Verbrauch", "deye_load_energy_total", ["deye_load_power"], 15, 2),
    ("Solarertrag", "deye_pv_energy_total", ["deye_pv1_power", "deye_pv2_power"], 15, 2),
]


def _n(v, d=0):
    """Zahl in deutscher Schreibweise."""
    return f"{v:,.{d}f}".replace(",", "x").replace(".", ",").replace("x", ".")


def _day(d: date):
    a = datetime(d.year, d.month, d.day, tzinfo=TZ)
    n = d + timedelta(days=1)
    return int(a.timestamp()), int(datetime(n.year, n.month, n.day, tzinfo=TZ).timestamp())


class Check:
    """Ein Prüflauf. findings: gefundene Fehler, count: durchgeführte Prüfungen. Fehlt eine erwartete Reihe den ganzen Tag,
    ist das selbst ein Fehler ("fehlt"), nie ein stilles Überspringen."""

    def __init__(self, day: date):
        self.day, self.findings, self.count = day, [], 0
        self.own, self.market = _day(day), _day(day - timedelta(days=1))
        self.missing = {False: {}, True: {}}        # Markt? -> {Metrik: Name}

    def span(self, market):
        return self.market if market else self.own

    def agg(self, fn, metric, span, arg=""):
        """Kennzahl über den ganzen Tag, z. B. max_over_time(m[86400s]). None = keine Daten."""
        s, e = span
        # Bereich (s, e]: der Wert um 0 Uhr des Folgetags gehört nicht dazu, darum 1 s früher enden
        return energy.one(f"{fn}({metric}[{e - s}s]{arg})", e - 1)

    def slots(self, fn, metric, span, step):
        """{Zeitpunkt: Wert} je Abschnitt (t-step, t]. Zeitpunkte sind Vielfache von step, sonst rundet VictoriaMetrics."""
        s, e = span
        res = energy.vm_range(f"{fn}({metric}[{step}s])", s + step, e, step)
        return {int(float(t)): float(v) for t, v in res[0]["values"]} if res else {}

    def add(self, kind, metric, level, text, market=False):
        self.findings.append({"id": f"{kind}:{metric}", "level": level, "text": text,
                              "day": (self.day - timedelta(days=1) if market else self.day).isoformat()})

    def gaps(self):
        for name, m, step, market in SERIES:
            s, e = self.span(market)
            have = self.slots("count_over_time", m, (s, e), step)
            if not have.keys() - {e}:       # der Wert um 0 Uhr gehört schon zum Folgetag
                self.missing[market][m] = name
                continue
            self.count += 1
            times = range(s + step, e + 1, step)
            longest = run = 0
            for t in times:
                run = 0 if t in have else run + 1
                longest = max(longest, run)
            gap, cover = longest * step / 60, 100 * sum(t in have for t in times) / len(times)
            if gap >= MAX_GAP_MIN or cover < MIN_COVER:
                self.add("luecke", m, "gelb", f"{name}: Lücke von {_n(gap)} min, {_n(cover)} % des Tages vorhanden", market)

    def limits(self):
        # Stromausfall an dem Tag (vom Sammler an allen drei Phasen erkannt)? Dann fallen Netzspannung und -frequenz auf 0.
        outage = bool(self.agg("max_over_time", "deye_grid_down", self.own))
        for name, m, lo, hi, unit, market, grid in LIMITS:
            span = self.span(market)
            mn, mx = self.agg("min_over_time", m, span), self.agg("max_over_time", m, span)
            if mn is None or mx is None:
                self.missing[market][m] = name
                continue
            self.count += 1
            n = 0
            if mn < lo and not (grid and outage):
                n += self.agg("count_le_over_time", m, span, f", {lo - 1e-6}") or 0
            if mx > hi:
                n += self.agg("count_gt_over_time", m, span, f", {hi}") or 0
            if n:
                self.add("grenze", m, "rot", f"{name}: {_n(n)}× unmöglicher Wert (Tag {_n(mn, 1)} bis {_n(mx, 1)} {unit}, "
                                             f"möglich {_n(lo)} bis {_n(hi)})", market)

    def counters(self):
        for name, m, per_day in COUNTERS:
            down, a, b = (self.agg(f, m, self.own) for f in ("decreases_over_time", "min_over_time", "max_over_time"))
            if a is None or b is None:
                self.missing[False][m] = name
                continue
            self.count += 1
            if down:
                self.add("zaehler", m, "rot", f"{name}: ist {_n(down)}× gesunken, darf nur steigen")
            elif b - a > per_day:
                self.add("zaehler", m, "rot", f"{name}: {_n(b - a)} kWh an einem Tag, möglich sind höchstens {per_day}")

    def moving(self):
        for name, m in MOVING:                      # fehlt die Reihe ganz, meldet das schon gaps()
            distinct = self.slots("distinct_over_time", m, self.own, 3600)
            full = {t for t, v in self.slots("count_over_time", m, self.own, 3600).items() if v >= 60}
            self.count += 1
            n = sum(1 for t, v in distinct.items() if t in full and v <= 1)
            if n:
                self.add("haengt", m, "gelb", f"{name}: {n} Stunde(n) lang exakt derselbe Wert, Messung hängt vermutlich")
        # kleinster und größter Wert je 5 min, damit auch ein einzelner Ausreißer auffällt
        lo, hi = (self.slots(f, "deye_battery_soc", self.own, 300) for f in ("min_over_time", "max_over_time"))
        self.count += 1
        jump = max((max(hi[t], hi.get(t + 300, hi[t])) - min(lo[t], lo.get(t + 300, lo[t])) for t in lo), default=0)
        if jump >= SOC_JUMP:
            self.add("sprung", "deye_battery_soc", "gelb", f"Ladestand: Sprung um {_n(jump)} Prozentpunkte in wenigen Minuten")

    def _pair(self, kind, metric, name, a, b, pct, absolute, unit, la, lb):
        """Zwei Reihen {Zeit: Wert} nur an gemeinsamen Zeitpunkten vergleichen: Lücken stören nicht, Zeitversatz fällt auf."""
        self.count += 1
        both = sorted(a.keys() & b.keys())
        if len(both) < 48:
            self.add(kind, metric, "gelb", f"{name}: {la} und {lb} haben nur {len(both)} gemeinsame Viertelstunden", True)
            return
        mean = lambda x: sum(x) / len(both)
        ma, mb, diff = mean([a[t] for t in both]), mean([b[t] for t in both]), mean([abs(a[t] - b[t]) for t in both])
        if diff > max(absolute, pct / 100 * max(abs(ma), abs(mb))):
            d = 2 if unit == "ct/kWh" else 0
            self.add(kind, metric, "gelb", f"{name}: {la} (Ø {_n(ma, d)}) und {lb} (Ø {_n(mb, d)}) weichen im Mittel "
                                           f"{_n(diff, d)} {unit} voneinander ab", True)

    def compare(self):
        for name, ma, mb, pct, absolute, unit in PAIRS:
            a, b = (self.slots("last_over_time", m, self.market, 900) for m in (ma, mb))
            for m, x, src in ((ma, a, "Energy-Charts"), (mb, b, "SMARD")):
                if not x:
                    self.missing[True].setdefault(m, f"{name} ({src})")
            if a and b and not self.missing[True].keys() & {ma, mb}:
                self._pair("vergleich", ma, name, a, b, pct, absolute, unit, "Energy-Charts", "SMARD")
        for name, counter, powers, pct, absolute in ENERGY:
            a, b = (self.agg(f, counter, self.own) for f in ("min_over_time", "max_over_time"))
            p = [self.agg("integrate", m, self.own) for m in powers]
            if a is None or b is None or None in p:
                continue                            # fehlende Zähler/Leistungen sind oben schon erfasst
            self.count += 1
            z, l = b - a, sum(p) / 3.6e6
            if abs(z - l) > max(absolute, pct / 100 * max(abs(z), abs(l))):
                self.add("energie", counter, "gelb", f"{name}: Zähler {_n(z, 1)} kWh, aus der Leistung {_n(l, 1)} kWh, passt nicht zusammen")
        # Summe der Nachbarländer = gemeldeter Saldo (findet fehlende oder doppelte Länder)
        s, e = self.market
        by = {r["metric"].get("__name__", ""): {int(float(t)): float(v) for t, v in r["values"]} for r in
              energy.vm_range('last_over_time({__name__=~"cbpf_flow_.*"}[900s]) keep_metric_names', s + 900, e, 900)}
        total = by.pop("cbpf_flow_sum", None)
        if total and not by:
            self.missing[True]["cbpf_flow_*"] = "Grenzflüsse der einzelnen Länder"
        elif total:
            lands = {t: sum(x[t] for x in by.values()) for t in total if all(t in x for x in by.values())}
            self._pair("summe", "cbpf_flow_sum", "Grenzflüsse", lands, total, 5, 200, "MW", "Länder zusammen", "Saldo")

    def day_prices(self):
        """Tagespreise für den Jahresvergleich im Tagesbericht (web/bericht.py, eigene Datei): Lücken, Grenzen, Vergleich mit
        den gespeicherten Viertelstundenpreisen. Noch keine Datei: Dann gibt es auch noch keinen Tagesbericht."""
        import bericht
        p = bericht.smard_datei()["preis"]
        if not p:
            return
        self.count += 1
        tag = self.day - timedelta(days=1)
        weg = sum((tag - timedelta(days=i)).isoformat() not in p for i in range(365))
        if weg > 5:
            self.add("luecke", "smard_tagespreis", "gelb", f"Tagespreise (SMARD): {weg} der letzten 365 Tage fehlen", True)
        lo, hi = bericht.PREIS_GRENZEN
        falsch = sum(not lo <= v <= hi for v in p.values())
        if falsch:
            self.add("grenze", "smard_tagespreis", "rot", f"Tagespreise (SMARD): {falsch}× unmöglicher Wert", True)
        soll, ist = self.agg("avg_over_time", EC + "price_day_ahead", self.market), p.get(tag.isoformat())
        if soll is not None and ist is not None and abs(soll - ist) > 0.3:
            self.add("vergleich", "smard_tagespreis", "gelb", f"Tagespreis (SMARD) {_n(ist, 2)} ct/kWh, aus den Viertelstunden "
                                                              f"(Energy-Charts) {_n(soll, 2)} ct/kWh", True)

    def redispatch(self):
        """Netzeingriffe je Tag für den Tagesbericht (web/factsx.py, eigene Datei): Kommt nichts mehr nach, sind Werte unmöglich?
        Die Netzbetreiber melden verspätet und nicht jeder Tag hat Eingriffe, darum erst nach einer Woche."""
        import factsx
        w = {t: v for m in factsx.rd_datei().values() for t, v in m["tage"].items()}
        if not w:
            return
        self.count += 1
        if max(w) < (self.day - timedelta(days=8)).isoformat():
            self.add("luecke", "redispatch_tag", "gelb", f"Netzeingriffe je Tag: letzter Wert vom {max(w)}", True)
        if any(not 0 <= v[1] <= v[0] + .01 or v[0] > factsx.RD_GRENZE for v in w.values()):
            self.add("grenze", "redispatch_tag", "rot", "Netzeingriffe je Tag: unmöglicher Wert", True)

    def wind_zonen(self):
        """Wind je Netzgebiet für den Tagesbericht (web/smard.py, eigene Datei): Lücken, unmögliche Werte, Summe gegen ganz Deutschland."""
        import smard
        w = smard.zonen_datei()["werte"]
        if not w:
            return
        self.count += 1
        tag = (self.day - timedelta(days=1)).isoformat()
        gebiete = [k for _, k in smard.GEBIET]
        weg = [k for k in gebiete if sum((self.day - timedelta(days=i)).isoformat() not in w.get(k, {}) for i in range(1, 366)) > 5]
        if weg:
            self.add("luecke", "smard_zonen", "gelb", f"Wind je Netzgebiet (SMARD): Tage fehlen bei {', '.join(weg)}", True)
        if any(not 0 <= v <= 60 for x in w.values() for v in x.values()):
            self.add("grenze", "smard_zonen", "rot", "Wind je Netzgebiet (SMARD): unmöglicher Wert", True)
        soll = next((x[4].get("Wind", 0) / 24000 for x in energy.mix_daily() if x[0].isoformat() == tag), None)
        if soll and all(tag in w.get(k, {}) for k in gebiete):
            ist = sum(w[k][tag] for k in gebiete)
            if abs(ist - soll) > max(1, .15 * soll):
                self.add("vergleich", "smard_zonen", "gelb", f"Wind: Netzgebiete zusammen {_n(ist, 1)} GW, ganz Deutschland {_n(soll, 1)} GW", True)

    def run(self):
        for step in (self.gaps, self.limits, self.counters, self.moving, self.compare, self.day_prices, self.redispatch, self.wind_zonen):
            step()
        for market, names in self.missing.items():
            if names:
                self.count += 1
                self.add("fehlt", ",".join(sorted(names)), "rot",
                         "Den ganzen Tag keine Werte gespeichert: " + ", ".join(names.values()), market)
        return {"day": self.day.isoformat(), "t": int(time.time()), "count": self.count, "findings": self.findings}


# --------------------------------------------------------------------------- Ablage und Meldung
def load():
    try:
        with open(FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"days": {}}


def save(st):
    with open(FILE + ".tmp", "w") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(FILE + ".tmp", FILE)


def alerts(days):
    """Was gemeldet wird: Rotes aus allen Tagen des letzten Laufs (nach einem Ausfall sind das mehrere), Gelbes nur, wenn
    es am Tag davor auch schon da war. Rückwirkend geprüfte Tage beim allerersten Lauf ("alt") stehen nur im Verlauf."""
    if not days:
        return []
    last, out = max(days), {}
    for k in sorted(days):
        x = days[k]
        if x.get("alt") or (k != last and x.get("t", 0) < days[last].get("t", 0) - 3600):
            continue
        prev = (date.fromisoformat(k) - timedelta(days=1)).isoformat()
        before = {f["id"] for f in days.get(prev, {}).get("findings", [])}
        for f in x["findings"]:
            if f["level"] == "rot" or f["id"] in before:
                out[f["id"]] = f
    return list(out.values())


def due(st, now):
    """Welche Tage sind zu prüfen (älteste zuerst)?"""
    last = now.date() - timedelta(days=1 if now.hour >= HOUR else 2)
    first = last - timedelta(days=BACKFILL - 1)
    return [d for d in (first + timedelta(days=i) for i in range(BACKFILL)) if d.isoformat() not in st["days"]]


def step(now):
    """Fällige Tage prüfen und speichern. Ein Fehler (z. B. Speicher nicht erreichbar) lässt den Tag offen: nächster Versuch."""
    st = load()
    todo = due(st, now)
    if todo and "start" not in st:
        st["start"] = todo[-1].isoformat()      # davor alles rückwirkend geprüft, auch wenn der erste Lauf abbricht
        save(st)
    for d in todo:
        res = Check(d).run()
        if d.isoformat() < st["start"]:
            res["alt"] = True
        st["days"][d.isoformat()] = res
        for old in sorted(st["days"])[:-KEEP_DAYS]:
            del st["days"][old]
        save(st)


def _loop():
    time.sleep(120)       # erst starten lassen
    while True:
        try:
            step(datetime.now(TZ))
        except Exception as e:
            print("datencheck:", e, flush=True)
        time.sleep(900)


def start():
    threading.Thread(target=_loop, daemon=True, name="datencheck").start()


@router.get("/datencheck")
def datencheck():
    days = load()["days"]
    last = days[max(days)] if days else None
    # age_h: Stunden seit dem Ende des zuletzt geprüften Tages (normal 6 bis 30)
    age = round((time.time() - _day(date.fromisoformat(last["day"]))[1]) / 3600, 1) if last else None
    return {"last": last, "alerts": alerts(days), "age_h": age,
            "history": [{"day": k, "rot": sum(f["level"] == "rot" for f in v["findings"]),
                         "gelb": sum(f["level"] == "gelb" for f in v["findings"]), "findings": v["findings"]} for k, v in sorted(days.items())][-14:]}
