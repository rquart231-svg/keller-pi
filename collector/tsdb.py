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


class Writer:
    def __init__(self):
        self.url = os.environ.get("TSDB_URL", "http://victoriametrics:8428") + "/write"
        self.buf = []
        self.last_err = 0

    def add(self, source, metric, value, ts=None):
        """ts: Unix-Sekunden (float); None = jetzt."""
        if value is None:
            return
        ts_ns = int((ts if ts is not None else time.time()) * 1e9)
        m = _safe.sub("_", metric)
        s = _safe.sub("_", source)
        self.buf.append(f"{s} {m}={float(value)} {ts_ns}")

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
