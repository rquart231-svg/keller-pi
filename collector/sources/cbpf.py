"""Physikalische Stromfluesse ueber die Grenzen Deutschlands je Nachbarland (Energy-Charts /cbpf, Daten ENTSO-E).

Gespeichert als cbpf_flow_<land> in MW, Vorzeichen: + = Import nach Deutschland, - = Export. 15-min-Werte.
Land "sum" = Saldo aller Grenzen. Energy-Charts liefert mit 45-60 min Verzug (ENTSO-E).
Ein Abruf je Lauf (heute + gestern), beim Start einmal days_back Tage nachholen. Nachladen seit 2015 fuer die
Dunkelflauten: tools/mix_history.py --flows (am PC, Tageswerte ins Archiv, NICHT in VictoriaMetrics).
"""
import logging
from datetime import date, timedelta

import requests

from . import ec_limit

log = logging.getLogger("cbpf")
API = "https://api.energy-charts.info"
# Energy-Charts-Landesname -> Kuerzel (wie eu_mix)
CC = {"Austria": "at", "Belgium": "be", "Czech Republic": "cz", "Denmark": "dk", "France": "fr", "Luxembourg": "lu",
      "Netherlands": "nl", "Norway": "no", "Poland": "pl", "Sweden": "se", "Switzerland": "ch", "sum": "sum"}


def fetch(session, start: date, end: date, country="de"):
    """[start, end) -> (unix_seconds, {kuerzel: [MW ...]}). Werte von Energy-Charts in GW."""
    ec_limit.wait()
    r = session.get(f"{API}/cbpf", timeout=120,
                    params={"country": country, "start": start.isoformat(), "end": end.isoformat()})
    r.raise_for_status()
    js = r.json()
    out = {}
    for c in js.get("countries", []):
        cc = CC.get(c.get("name"))
        if cc:
            out[cc] = [None if v is None else round(v * 1000, 1) for v in c.get("data", [])]
    return js.get("unix_seconds", []), out


class Source:
    def __init__(self, name, cfg):
        self.name = name
        self.days_back = cfg.get("days_back", 7)
        self.backfilled = False
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "keller-pi/1.0"

    def series(self):
        start = date.today() - timedelta(days=1 if self.backfilled else self.days_back)
        ts, by = fetch(self.s, start, date.today() + timedelta(days=1))
        out = [(f"flow_{cc}", t, v, "MW") for cc, vals in by.items() for t, v in zip(ts, vals) if v is not None]
        self.backfilled = True
        log.info("Grenzfluesse: %d Werte, %d Laender", len(out), len(by))
        return out

    def read(self):
        return []
