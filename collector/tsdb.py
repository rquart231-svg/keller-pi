"""Langzeitspeicher: VictoriaMetrics (Zeitreihen-Datenbank, sehr sparsam).

Jeder gelesene Wert wird ohne Ausduennung gespeichert, dauerhaft.
Schreiben per Influx-Line-Protokoll an /write; Metrikname = <quelle>_<wert>, z. B. deye_grid_frequency.
Faellt VictoriaMetrics kurz aus, werden bis zu MAX_BUFFER Zeilen gepuffert und nachgeliefert.
"""
import logging
import os
import re
import time

import requests

log = logging.getLogger("tsdb")
MAX_BUFFER = 200_000
_safe = re.compile(r"[^a-zA-Z0-9_]")


DEDUP_MS = 100      # muss zu -dedup.minScrapeInterval in docker-compose.yml passen


def version_ts(t, now):
    """Zeitstempel fuer einen Wert, der spaeter korrigiert werden kann.

    VictoriaMetrics kann nicht ueberschreiben: Bei gleichem Zeitstempel bleibt der GROESSERE Wert, Korrekturen nach unten
    gingen also verloren (gefunden vom Datencheck am 22.12.2026: Stromimport am 20.12. um 10 bis 20 % zu hoch).
    Innerhalb eines Dedup-Fensters (t-100 ms, t] gewinnt dagegen der juengste Zeitstempel. Darum rueckt eine Fassung
    umso naeher an t, je spaeter sie geladen wurde: 48 h lang in Stufen von 30 min, danach bis 7, bis 30 und ueber 30 Tage.
    Grenzen: Innerhalb EINER Stufe bleibt weiter der groessere Wert. Punkte, die vor dem 22.12.2026 genau auf t gespeichert
    wurden, gewinnen immer und lassen sich so nicht mehr korrigieren.
    Fuer Abfragen je Viertelstunde aendert sich nichts; wer Rohpunkte exportiert, muss auf Sekunden runden."""
    age_h = max(0.0, now - t) / 3600
    step = 1 + int(age_h * 2) if age_h < 48 else 97 if age_h < 168 else 98 if age_h < 720 else 99
    return t - (DEDUP_MS - step) / 1000


class Writer:
    def __init__(self):
        self.url = os.environ.get("TSDB_URL", "http://victoriametrics:8428") + "/write"
        self.buf = []
        self.last_err = 0

    def add(self, source, metric, value, ts=None):
        """ts: Unix-Sekunden (float); None = jetzt."""
        if value is None:
            return
        ts_ns = round((ts if ts is not None else time.time()) * 1000) * 1_000_000   # ms, feiner speichert VM nicht
        m = _safe.sub("_", metric)
        s = _safe.sub("_", source)
        self.buf.append(f"{s} {m}={float(value)} {ts_ns}")

    def add_market(self, source, metric, value, ts, unit):
        """Werte, die die Quelle spaeter noch korrigiert (Strommarkt, MW/MWh): die neueste Fassung soll gelten."""
        if value is not None and unit in ("MW", "MWh"):
            ts = version_ts(ts, time.time())
        self.add(source, metric, value, ts)

    def flush(self):
        """True, wenn alles gespeichert wurde (fuer den Herzschlag in health.py)."""
        if not self.buf:
            return False
        try:
            r = requests.post(self.url, data="\n".join(self.buf).encode(), timeout=5)
            r.raise_for_status()
            self.buf.clear()
            return True
        except Exception as e:
            if time.time() - self.last_err > 60:
                log.warning("VictoriaMetrics nicht erreichbar (%s), puffere %d Werte", e, len(self.buf))
                self.last_err = time.time()
            if len(self.buf) > MAX_BUFFER:
                del self.buf[: len(self.buf) - MAX_BUFFER]
