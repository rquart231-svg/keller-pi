"""Boersenpreis und Strommix nachladen (amtliche Quellen) und in den Langzeitspeicher schreiben.

Aufruf auf dem Pi:
    docker compose run --rm collector python backfill.py --weeks 2
Tageswerte der Erzeugung seit 2015 (fuer die Dunkelflauten-Auswertung, einmalig, ca. 10-60 min):
    docker compose run --rm collector python backfill.py --daily-since 2015-01-01
Strommix der EU-Laender je Tag seit 2015 (CO2-Laendervergleich, einmalig, ca. 2-3 h wegen Fair Use):
    docker compose run --rm collector python backfill.py --countries-since 2015-01-01
Mehrfaches Laden schadet nicht: je Zeitpunkt gilt eine Fassung, in der Regel die spaeter geladene
(Grenzen: siehe tsdb.version_ts, alte Werte lassen sich damit nicht nach unten korrigieren).
"""
import argparse
import logging
from datetime import datetime

import tsdb
from datetime import date, timedelta

import requests

from sources import energy_charts, eu_mix, smard

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weeks", type=int, default=1, help="so viele Wochen zurueck (SMARD)")
    ap.add_argument("--no-energy-charts", action="store_true")
    ap.add_argument("--daily-since", help="nur SMARD-Tageswerte der Erzeugung ab diesem Datum (JJJJ-MM-TT) laden")
    ap.add_argument("--countries-since", help="nur EU-Strommix je Tag (Energy-Charts) ab diesem Datum laden")
    a = ap.parse_args()
    w = tsdb.Writer()
    if a.countries_since:
        ses = requests.Session()
        ses.headers["User-Agent"] = "keller-pi/1.0"
        d, end = date.fromisoformat(a.countries_since), date.today()
        while d < end:
            nxt = min(date(d.year + (d.month > 6), 7 if d.month <= 6 else 1, 1), end)   # Halbjahres-Stuecke
            for c in eu_mix.COUNTRIES:
                try:
                    pts = eu_mix.fetch_days(ses, c, d, nxt)
                except Exception as e:
                    logging.warning("%s %s: %s", c, d, e)
                    continue
                for m, t, v, u in pts:
                    w.add_market("eu_mix", m, v, t, u)
                w.flush()
                logging.info("EU-Strommix %s ab %s: %d Werte", c, d, len(pts))
            d = nxt
        return
    if a.daily_since:
        since = datetime.fromisoformat(a.daily_since).timestamp()
        pts = smard.Source("smard", {}).daily_series(since=since)
        for m, t, v, u in pts:
            w.add_market("smard", m, v, t, u)
            if len(w.buf) >= 20000:
                w.flush()
        w.flush()
        logging.info("smard Tageswerte: %d Werte gespeichert", len(pts))
        return
    jobs = [("smard", smard.Source("smard", {"weeks_back": a.weeks}))]
    if not a.no_energy_charts:
        jobs.append(("energy_charts", energy_charts.Source("energy_charts", {"days_back": min(7 * a.weeks, 60)})))
    for name, src in jobs:
        n = 0
        for m, t, v, u in src.series():
            w.add_market(name, m, v, t, u)
            n += 1
            if len(w.buf) >= 20000:
                w.flush()
        w.flush()
        logging.info("%s: %d Werte gespeichert", name, n)


if __name__ == "__main__":
    main()
