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
]
MAX_GAP_MIN = 60
MIN_COVER = 90

# Grenzen: Name, Metrik, unten, oben, Einheit, Markt?, Ausfallwert (Werte bis hierhin = Stromausfall, kein Fehler)
LIMITS = [
    ("Netzfrequenz", "deye_grid_frequency", 49, 51, "Hz", False, 40),
    ("Spannung L1", "deye_grid_l1_voltage", 180, 270, "V", False, 150),
    ("Spannung L2", "deye_grid_l2_voltage", 180, 270, "V", False, 150),
    ("Spannung L3", "deye_grid_l3_voltage", 180, 270, "V", False, 150),
    ("Ladestand", "deye_battery_soc", 0, 100, "%", False, None),
    ("Akku-Leistung", "deye_battery_power", -16000, 16000, "W", False, None),
    ("Akku-Spannung", "deye_battery_voltage", 40, 60, "V", False, None),
    ("Akku-Temperatur", "deye_battery_temp", -10, 60, "°C", False, None),
    ("Solarleistung Carport", "deye_pv1_power", 0, 10000, "W", False, None),
    ("Solarleistung Büro", "deye_pv2_power", 0, 5000, "W", False, None),
    ("Hausverbrauch", "deye_load_power", -200, 30000, "W", False, None),     # Hausanschluss 35 A = 24 kW
    ("Netzleistung", "deye_grid_power", -30000, 30000, "W", False, None),
    ("Verbrauch Deutschland", EC + "power_load", 25000, 95000, "MW", True, None),
    ("Solar Deutschland", EC + "power_solar", -50, 100000, "MW", True, None),
    ("Wind an Land", EC + "power_wind_onshore", -50, 75000, "MW", True, None),
    ("Wind auf See", EC + "power_wind_offshore", -50, 12000, "MW", True, None),
    ("Börsenpreis", EC + "price_day_ahead", -50, 400, "ct/kWh", True, None),  # EPEX-Grenzen -500 / 4000 €/MWh
    ("Grenzflüsse gesamt", "cbpf_flow_sum", -35000, 35000, "MW", True, None),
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
SOC_JUMP = 15       # Prozentpunkte in 5 min (mit 10 kW sind es höchstens 4)

# Vergleich zweier Quellen (Tagesmittel): Name, A, B, erlaubt in %, erlaubt absolut (der größere Wert gilt), Einheit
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
    """Ein Prüflauf. findings: gefundene Fehler, skipped: nicht prüfbar (keine Daten), count: durchgeführte Prüfungen."""

    def __init__(self, day: date):
        self.day, self.findings, self.skipped, self.count = day, [], [], 0
        self.own, self.market = _day(day), _day(day - timedelta(days=1))

    def span(self, market):
        return self.market if market else self.own

    def agg(self, fn, metric, span, arg=""):
        """Kennzahl über den ganzen Tag, z. B. max_over_time(m[86400s]). None = keine Daten."""
        s, e = span
        # Bereich (s, e]: der Wert um 0 Uhr des Folgetags gehört nicht dazu, darum 1 s früher enden
        return energy.one(f"{fn}({metric}[{e - s}s]{arg})", e - 1)

    def add(self, kind, metric, level, text, market=False):
        self.findings.append({"id": f"{kind}:{metric}", "level": level, "text": text,
                              "day": (self.day - timedelta(days=1) if market else self.day).isoformat()})

    def gaps(self):
        for name, m, step, market in SERIES:
            s, e = self.span(market)
            self.count += 1
            res = energy.vm_range(f"count_over_time({m}[{step}s])", s + step, e, step)
            have = {int(float(t)) for t, v in res[0]["values"] if float(v) > 0} if res else set()
            slots = range(s + step, e + 1, step)   # Vielfache der Schrittweite, sonst rundet VictoriaMetrics selbst
            if not have:
                self.add("luecke", m, "rot", f"{name}: den ganzen Tag keine Werte gespeichert", market)
                continue
            longest = run = 0
            for t in slots:
                run = 0 if t in have else run + 1
                longest = max(longest, run)
            gap, cover = longest * step / 60, 100 * sum(t in have for t in slots) / len(slots)
            if gap >= MAX_GAP_MIN or cover < MIN_COVER:
                self.add("luecke", m, "gelb", f"{name}: Lücke von {_n(gap)} min, {_n(cover)} % des Tages vorhanden", market)

    def limits(self):
        for name, m, lo, hi, unit, market, dead in LIMITS:
            span = self.span(market)
            mn, mx = self.agg("min_over_time", m, span), self.agg("max_over_time", m, span)
            if mn is None or mx is None:
                self.skipped.append(name)
                continue
            self.count += 1
            if lo <= mn and mx <= hi:
                continue
            # genau zählen; Werte bis "dead" sind Stromausfall (Netz weg = 0 Hz / 0 V) und kein Messfehler
            low = self.agg("count_le_over_time", m, span, f", {lo - 1e-6}") or 0
            if dead is not None:
                low -= self.agg("count_le_over_time", m, span, f", {dead}") or 0
            n = low + (self.agg("count_gt_over_time", m, span, f", {hi}") or 0)
            if n > 0:
                self.add("grenze", m, "rot", f"{name}: {_n(n)} unmögliche Werte (Tag {_n(mn, 1)} bis {_n(mx, 1)} {unit}, "
                                             f"möglich {_n(lo)} bis {_n(hi)})", market)

    def counters(self):
        for name, m, per_day in COUNTERS:
            down, a, b = (self.agg(f, m, self.own) for f in ("decreases_over_time", "min_over_time", "max_over_time"))
            if a is None or b is None:
                self.skipped.append(name)
                continue
            self.count += 1
            if down:
                self.add("zaehler", m, "rot", f"{name}: ist {_n(down)}× gesunken, darf nur steigen")
            elif b - a > per_day:
                self.add("zaehler", m, "rot", f"{name}: {_n(b - a)} kWh an einem Tag, möglich sind höchstens {per_day}")

    def moving(self):
        s, e = self.own
        for name, m in MOVING:
            res = energy.vm_range(f"distinct_over_time({m}[1h])", s + 3600, e, 3600)
            cnt = energy.vm_range(f"count_over_time({m}[1h])", s + 3600, e, 3600)
            if not res or not cnt:
                self.skipped.append(name + " (hängt)")
                continue
            self.count += 1
            full = {t for t, v in cnt[0]["values"] if float(v) >= 60}      # nur Stunden mit genug Messungen
            n = sum(1 for t, v in res[0]["values"] if t in full and float(v) <= 1)
            if n:
                self.add("haengt", m, "gelb", f"{name}: {n} Stunde(n) lang exakt derselbe Wert, Messung hängt vermutlich")
        res = energy.vm_range("last_over_time(deye_battery_soc[5m])", s + 300, e, 300)
        if res:
            self.count += 1
            pts = [(float(t), float(v)) for t, v in res[0]["values"]]
            jump = max((abs(b[1] - a[1]) for a, b in zip(pts, pts[1:]) if b[0] - a[0] <= 300), default=0)
            if jump >= SOC_JUMP:
                self.add("sprung", "deye_battery_soc", "gelb", f"Ladestand: Sprung um {_n(jump)} Prozentpunkte in 5 min")
        else:
            self.skipped.append("Ladestand (Sprünge)")

    def _cmp(self, kind, metric, name, a, b, pct, absolute, unit, la, lb, market, digits=0):
        self.count += 1
        if abs(a - b) > max(absolute, pct / 100 * max(abs(a), abs(b))):
            self.add(kind, metric, "gelb", f"{name}: {la} {_n(a, digits)}, {lb} {_n(b, digits)} {unit}, passt nicht zusammen", market)

    def compare(self):
        for name, ma, mb, pct, absolute, unit in PAIRS:
            a, b = self.agg("avg_over_time", ma, self.market), self.agg("avg_over_time", mb, self.market)
            if a is None or b is None:
                self.skipped.append(name + " (Zweitquelle)")
                continue
            self._cmp("vergleich", ma, name, a, b, pct, absolute, unit, "Energy-Charts", "SMARD", True,
                      2 if unit == "ct/kWh" else 0)
        for name, counter, powers, pct, absolute in ENERGY:
            a, b = (self.agg(f, counter, self.own) for f in ("min_over_time", "max_over_time"))
            p = [self.agg("integrate", m, self.own) for m in powers]
            if a is None or b is None or None in p:
                self.skipped.append(name + " (Zähler gegen Leistung)")
                continue
            self._cmp("energie", counter, name, b - a, sum(p) / 3.6e6, pct, absolute, "kWh", "Zähler", "aus der Leistung", False, 1)
        # Summe der Nachbarländer = gemeldeter Saldo (findet fehlende oder doppelte Länder)
        s, e = self.market
        by = {r["metric"].get("__name__", ""): float(r["value"][1]) for r in
              energy.vm_instant(f'avg_over_time({{__name__=~"cbpf_flow_.*"}}[{e - s}s]) keep_metric_names', e - 1)}
        total = by.pop("cbpf_flow_sum", None)
        if total is None or not by:
            self.skipped.append("Grenzflüsse (Summe)")
        else:
            self._cmp("summe", "cbpf_flow_sum", "Grenzflüsse", sum(by.values()), total, 5, 200, "MW", "Länder zusammen", "Saldo", True)

    def run(self):
        for step in (self.gaps, self.limits, self.counters, self.moving, self.compare):
            step()
        return {"day": self.day.isoformat(), "t": int(time.time()), "count": self.count,
                "findings": self.findings, "skipped": self.skipped}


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
    """Was gemeldet wird: vom letzten Lauf alles Rote, Gelbes nur, wenn es am Vortag auch schon da war."""
    if not days:
        return []
    last = max(days)
    prev = (date.fromisoformat(last) - timedelta(days=1)).isoformat()
    before = {f["id"] for f in days.get(prev, {}).get("findings", [])}
    return [f for f in days[last]["findings"] if f["level"] == "rot" or f["id"] in before]


def due(st, now):
    """Welche Tage sind zu prüfen (älteste zuerst)?"""
    last = now.date() - timedelta(days=1 if now.hour >= HOUR else 2)
    first = last - timedelta(days=BACKFILL - 1)
    return [d for d in (first + timedelta(days=i) for i in range(BACKFILL)) if d.isoformat() not in st["days"]]


def step(now):
    """Fällige Tage prüfen und speichern. Ein Fehler (z. B. Speicher nicht erreichbar) lässt den Tag offen: nächster Versuch."""
    st = load()
    for d in due(st, now):
        st["days"][d.isoformat()] = Check(d).run()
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
                         "gelb": sum(f["level"] == "gelb" for f in v["findings"])} for k, v in sorted(days.items())][-14:]}
