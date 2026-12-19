"""Energy-Charts (Fraunhofer ISE, https://api.energy-charts.info): Börsenstrompreis und Strommix.

Öffentliche, amtlich-wissenschaftliche Datenquelle, kein Konto nötig. Höchstens 2 Abrufe pro Minute.
Liefert Zeitreihen mit eigenen Zeitstempeln (Methode series()), die direkt in den Langzeitspeicher gehen.
  - Day-Ahead-Preis Gebotszone DE-LU (EUR/MWh, seit 1.10.2025 in 15-min-Schritten), inkl. morgen ab ca. 13 Uhr
  - Öffentliche Nettostromerzeugung Deutschland je Energieträger (MW, 15 min)
"""
import logging
import re
from datetime import date, timedelta

import requests

from . import ec_limit

log = logging.getLogger("energy_charts")
API = "https://api.energy-charts.info"
_safe = re.compile(r"[^a-z0-9]+")


def _key(name):
    return _safe.sub("_", name.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")).strip("_")


class Source:
    def __init__(self, name, cfg):
        self.name = name
        self.cfg = cfg
        self.bzn = cfg.get("bzn", "DE-LU")
        self.country = cfg.get("country", "de")
        self.days_back = cfg.get("days_back", 2)       # beim Start: so viele Tage nachholen
        self.backfilled = False
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "keller-pi/1.0"

    def _get(self, path, **params):
        ec_limit.wait()   # Fair Use: max. 2 Abrufe pro Minute (gemeinsam mit eu_mix/cbpf)
        r = self.session.get(f"{API}/{path}", params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def series(self):
        """Rueckgabe: Liste (metric, unix_ts, value, unit). Doppelte Zeitpunkte ueberschreibt der Speicher nicht doppelt."""
        start = date.today() - timedelta(days=self.days_back if not self.backfilled else 1)
        end = date.today() + timedelta(days=1)
        out = []
        p = self._get("price", bzn=self.bzn, start=start.isoformat(), end=end.isoformat())
        for t, v in zip(p.get("unix_seconds", []), p.get("price", [])):
            if v is not None:
                out.append(("price_day_ahead", t, v / 10, "ct/kWh"))   # EUR/MWh -> ct/kWh
        pw = self._get("public_power", country=self.country, start=start.isoformat(), end=end.isoformat())
        ts = pw.get("unix_seconds", [])
        for pt in pw.get("production_types", []):
            k = "power_" + _key(pt["name"])
            for t, v in zip(ts, pt.get("data", [])):
                if v is not None:
                    out.append((k, t, v, "MW"))
        self.backfilled = True
        log.info("Energy-Charts: %d Werte (Preis %d)", len(out), sum(1 for o in out if o[0] == "price_day_ahead"))
        return out

    def read(self):
        """Fuer die Live-Anzeige: aktueller Preis und aktueller Anteil Erneuerbare."""
        return []
