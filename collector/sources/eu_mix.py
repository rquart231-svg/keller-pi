"""Strommix europaeischer Laender je Tag (Fraunhofer ISE Energy-Charts, Daten von ENTSO-E) fuer den CO2-Laendervergleich
in der Dunkelflauten-Auswertung. Gespeichert als eu_mix_<land>_<energietraeger> = MWh je Kalendertag (Europe/Berlin),
Zeitstempel = Tagesbeginn. Nur Erzeugungsarten, keine Last/Handel/Anteile.

Fair Use Energy-Charts: hoechstens 2 Abrufe pro Minute -> gemeinsame Bremse ec_limit (31 s Abstand).
Laufend: einmal am Tag die letzten 3 Tage je Land. Nachladen seit 2015: backfill.py --countries-since 2015-01-01
"""
import logging
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from . import ec_limit

log = logging.getLogger("eu_mix")
API = "https://api.energy-charts.info"
TZ = ZoneInfo("Europe/Berlin")
COUNTRIES = ["fr", "pl", "cz", "at", "ch", "nl", "be", "dk", "se", "no", "lu", "it", "es", "eu"]   # alle Nachbarn mit Grenzleitung
_safe = re.compile(r"[^a-z0-9]+")
_skip = re.compile(r"load|residual|share|cross_border|consumption|import|export")


def _key(name):
    return _safe.sub("_", name.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")).strip("_")


def fetch_days(session, country, start: date, end: date):
    """[start, end) eines Landes -> Liste (metric, ts Tagesbeginn, MWh, "MWh")."""
    ec_limit.wait()
    r = session.get(f"{API}/public_power", timeout=120,
                    params={"country": country, "start": start.isoformat(), "end": end.isoformat()})
    r.raise_for_status()
    pw = r.json()
    ts = pw.get("unix_seconds", [])
    if len(ts) < 2:
        return []
    out = []
    for pt in pw.get("production_types", []):
        k = _key(pt["name"])
        if _skip.search(k):
            continue
        days = {}
        for i, (t, v) in enumerate(zip(ts, pt.get("data", []))):
            if v is None or v <= 0:
                continue
            dt = (ts[i + 1] - t) if i + 1 < len(ts) else (t - ts[i - 1])
            d = datetime.fromtimestamp(t, TZ).date()
            if start <= d < end:
                days[d] = days.get(d, 0.0) + v * dt / 3600
        for d, mwh in days.items():
            out.append((f"{country}_{k}", datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp(), round(mwh, 1), "MWh"))
    return out


class Source:
    def __init__(self, name, cfg):
        self.name = name
        self.countries = cfg.get("countries", COUNTRIES)
        self.done = None
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "keller-pi/1.0"

    def series(self):
        today = date.today()
        if self.done == today or datetime.now().hour < 4:
            return []
        out = []
        for c in self.countries:
            try:
                out += fetch_days(self.s, c, today - timedelta(days=3), today)
            except Exception as e:
                log.warning("Energy-Charts %s: %s", c, e)
        self.done = today
        log.info("EU-Strommix: %d Tageswerte", len(out))
        return out

    def read(self):
        return []
