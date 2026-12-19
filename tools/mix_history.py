"""Archiv der Strommix-Tageswerte seit 2015 bauen (fuer Dunkelflauten, CO2, Laendervergleich). Laeuft am PC, NICHT auf dem Pi.

Warum: Alte Monate in VictoriaMetrics einzuschreiben bringt den Pi 3 (1 GB) zum Absturz (16.12.2026).
Deshalb eine kleine SQLite-Datei, die die Web-App nur liest (data/web/mix_history.sqlite auf dem Pi).

Tabelle day(cc, day, key, mwh): cc = Land ("de" = SMARD-Tageswerte, sonst Energy-Charts/ENTSO-E),
key = Quell-Schluessel (SMARD "gen_solar" ..., Energy-Charts "nuclear", "fossil_gas" ...), mwh = Tagessumme.

Aufruf am PC (im Repo-Ordner, Python 3 mit requests):
    python tools/mix_history.py --out mix_history.sqlite --since 2015-01-01            # alles, EU dauert 2-3 h (Fair Use)
    python tools/mix_history.py --out mix_history.sqlite --import-lines datei.txt      # fruehere Ausgabe (Line-Protokoll) uebernehmen
    python tools/mix_history.py --out mix_history.sqlite --capacity                    # installierte Leistung (Auslastung)
    python tools/mix_history.py --out mix_history.sqlite --flows --since 2015-01-01    # Grenzfluesse je Land (~45 min)
Abbrechen und neu starten geht: schon vorhandene Halbjahre je Land werden uebersprungen.
Danach:  scp mix_history.sqlite pi@192.168.178.63:keller-pi/data/web/
"""
import argparse
import logging
import os
import sqlite3
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "collector"))
import requests  # noqa: E402

from sources import cbpf, eu_mix, smard  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("mix_history")


def open_db(path):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE IF NOT EXISTS day (cc TEXT, day TEXT, key TEXT, mwh REAL, PRIMARY KEY (cc, day, key))")
    con.execute("CREATE TABLE IF NOT EXISTS flow (cc TEXT, day TEXT, imp REAL, exp REAL, PRIMARY KEY (cc, day))")
    con.execute("CREATE TABLE IF NOT EXISTS cap (cc TEXT, year INTEGER, key TEXT, mw REAL, PRIMARY KEY (cc, year, key))")
    return con


def put(con, rows):
    con.executemany("INSERT OR REPLACE INTO day VALUES (?,?,?,?)", rows)
    con.commit()


def dstr(ts):
    return datetime.fromtimestamp(ts + 7200, TZ).date().isoformat()   # Zeitstempel = Tagesbeginn, +2 h gegen Sommerzeit


def import_lines(con, path):
    """Influx-Line-Protokoll ('smard day_gen_solar=123.0 <ns>' / 'eu_mix fr_nuclear=... <ns>') uebernehmen."""
    rows = []
    for line in open(path, encoding="utf-8"):
        p = line.split()
        if len(p) != 3 or "=" not in p[1]:
            continue
        m, v = p[1].split("=", 1)
        d = dstr(int(p[2]) / 1e9)
        if p[0] == "smard" and m.startswith("day_"):
            rows.append(("de", d, m[4:], float(v)))
        elif p[0] == "eu_mix":
            cc, key = m.split("_", 1)
            rows.append((cc, d, key, float(v)))
    put(con, rows)
    log.info("%s: %d Zeilen uebernommen", path, len(rows))


def capacity(con, ses, country="de"):
    """Installierte Leistung je Jahr (Jahresende) von Energy-Charts -> Tabelle cap (MW)."""
    import re
    r = ses.get(f"{eu_mix.API}/installed_power", timeout=60,
                params={"country": country, "time_step": "yearly"})
    r.raise_for_status()
    js = r.json()
    years = [int(re.search(r"(19|20)\d\d", str(t)).group(0)) for t in js.get("time", [])]
    rows = []
    for pt in js.get("production_types", []):
        key = eu_mix._key(pt["name"])
        for y, v in zip(years, pt.get("data", [])):
            if v is not None:
                rows.append((country, y, key, float(v) * (1000 if float(v) < 2000 else 1)))   # GW -> MW
    put_cap = "INSERT OR REPLACE INTO cap VALUES (?,?,?,?)"
    con.executemany(put_cap, rows)
    con.commit()
    log.info("Installierte Leistung %s: %s", country,
             {y: round(sum(r[3] for r in rows if r[1] == y and r[2] in ("wind_onshore", "wind_offshore", "solar_ac", "solar")))
              for y in sorted(set(years))})


def flows(con, ses, since):
    """Physikalische Grenzfluesse je Nachbarland -> Tabelle flow (MWh je Tag: imp = nach DE, exp = aus DE)."""
    d, end = since, date.today()
    while d < end:
        nxt = min(date(d.year + (d.month > 9), (d.month - 1) // 3 * 3 % 12 + 4 if d.month <= 9 else 1, 1), end)
        have = con.execute("SELECT COUNT(DISTINCT day) FROM flow WHERE day>=? AND day<?",
                           (d.isoformat(), nxt.isoformat())).fetchone()[0]
        if have >= (nxt - d).days - 1:
            d = nxt
            continue
        try:
            ts, by = cbpf.fetch(ses, d, nxt)
        except Exception as e:
            log.warning("Grenzfluesse ab %s: %s", d, e)
            d = nxt
            continue
        rows = {}
        for cc, vals in by.items():
            for i, (t, v) in enumerate(zip(ts, vals)):
                if v is None:
                    continue
                dt = (ts[i + 1] - t) if i + 1 < len(ts) else (t - ts[i - 1] if i else 3600)
                day = datetime.fromtimestamp(t, TZ).date()
                if not (d <= day < nxt):
                    continue
                x = rows.setdefault((cc, day.isoformat()), [0.0, 0.0])
                x[0 if v > 0 else 1] += abs(v) * dt / 3600
        con.executemany("INSERT OR REPLACE INTO flow VALUES (?,?,?,?)",
                        [(cc, day, round(a, 1), round(b, 1)) for (cc, day), (a, b) in rows.items()])
        con.commit()
        log.info("Grenzfluesse ab %s: %d Tageswerte", d, len(rows))
        d = nxt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="mix_history.sqlite")
    ap.add_argument("--since", default="2015-01-01")
    ap.add_argument("--import-lines", action="append", default=[])
    ap.add_argument("--no-smard", action="store_true")
    ap.add_argument("--no-eu", action="store_true")
    ap.add_argument("--capacity", action="store_true", help="nur installierte Leistung (Jahreswerte) laden")
    ap.add_argument("--flows", action="store_true", help="nur Grenzfluesse je Land (Tageswerte) laden")
    a = ap.parse_args()
    con = open_db(a.out)
    for f in a.import_lines:
        import_lines(con, f)
    if a.import_lines:
        return
    if a.capacity:
        ses = requests.Session()
        ses.headers["User-Agent"] = "keller-pi/1.0"
        capacity(con, ses)
        return
    since = date.fromisoformat(a.since)
    if a.flows:
        ses = requests.Session()
        ses.headers["User-Agent"] = "keller-pi/1.0"
        flows(con, ses, since)
        return
    if not a.no_smard:
        pts = smard.Source("smard", {}).daily_series(since=datetime(since.year, since.month, since.day, tzinfo=TZ).timestamp())
        put(con, [("de", dstr(t), m[4:], v) for m, t, v, u in pts])
        log.info("SMARD: %d Tageswerte", len(pts))
    if not a.no_eu:
        ses = requests.Session()
        ses.headers["User-Agent"] = "keller-pi/1.0"
        d, end = since, date.today()
        while d < end:
            nxt = min(date(d.year + (d.month > 6), 7 if d.month <= 6 else 1, 1), end)
            for c in eu_mix.COUNTRIES:
                have = con.execute("SELECT COUNT(DISTINCT day) FROM day WHERE cc=? AND day>=? AND day<?",
                                   (c, d.isoformat(), nxt.isoformat())).fetchone()[0]
                if have >= (nxt - d).days - 1:
                    continue
                try:
                    pts = eu_mix.fetch_days(ses, c, d, nxt)
                except Exception as e:
                    log.warning("%s ab %s: %s", c, d, e)
                    continue
                put(con, [(c, dstr(t), m.split("_", 1)[1], v) for m, t, v, u in pts])
                log.info("%s ab %s: %d Werte", c, d, len(pts))
            d = nxt
    n = con.execute("SELECT cc, MIN(day), MAX(day), COUNT(DISTINCT day) FROM day GROUP BY cc").fetchall()
    for row in n:
        log.info("Archiv %s: %s bis %s, %d Tage", *row)


if __name__ == "__main__":
    main()
