"""Boersenpreis und Strommix nachladen (amtliche Quellen) und in den Langzeitspeicher schreiben.

Aufruf auf dem Pi:
    docker compose run --rm collector python backfill.py --weeks 2
Doppelte Zeitpunkte speichert VictoriaMetrics nur einmal (Deduplizierung), mehrfaches Laden schadet nicht.
"""
import argparse
import logging

import tsdb
from sources import energy_charts, smard

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weeks", type=int, default=1, help="so viele Wochen zurueck (SMARD)")
    ap.add_argument("--no-energy-charts", action="store_true")
    a = ap.parse_args()
    w = tsdb.Writer()
    jobs = [("smard", smard.Source("smard", {"weeks_back": a.weeks}))]
    if not a.no_energy_charts:
        jobs.append(("energy_charts", energy_charts.Source("energy_charts", {"days_back": min(7 * a.weeks, 60)})))
    for name, src in jobs:
        n = 0
        for m, t, v, u in src.series():
            w.add(name, m, v, t)
            n += 1
            if len(w.buf) >= 20000:
                w.flush()
        w.flush()
        logging.info("%s: %d Werte gespeichert", name, n)


if __name__ == "__main__":
    main()
