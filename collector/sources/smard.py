"""SMARD – Strommarktdaten der Bundesnetzagentur (https://www.smard.de). Amtliche Quelle, offene Daten (CC BY 4.0).

Abruf ohne Konto ueber die oeffentlichen JSON-Dateien, die auch die SMARD-Webseite nutzt:
  /app/chart_data/{filter}/{region}/index_{aufloesung}.json            -> Liste der Wochen-Startzeitpunkte
  /app/chart_data/{filter}/{region}/{filter}_{region}_{aufloesung}_{ts}.json -> series [[ms, wert], ...]
Werte: Preise in EUR/MWh (gespeichert als ct/kWh), Erzeugung/Verbrauch in MWh je Intervall
(gespeichert als mittlere Leistung in MW, damit 15-min- und Stundenwerte vergleichbar sind).
"""
import logging
import time
from datetime import date

import requests

log = logging.getLogger("smard")
BASE = "https://www.smard.de/app/chart_data"

# Filter-IDs laut SMARD (Downloadcenter / API-Doku)
FILTERS = {
    4169: ("price_day_ahead_de_lu", "price"),
    410: ("load_total", "power"),            # Netzlast (Stromverbrauch gesamt)
    4068: ("gen_solar", "power"),
    4067: ("gen_wind_onshore", "power"),
    1225: ("gen_wind_offshore", "power"),
    4066: ("gen_biomass", "power"),
    1226: ("gen_hydro", "power"),
    1228: ("gen_other_renewable", "power"),
    1223: ("gen_lignite", "power"),
    4069: ("gen_hard_coal", "power"),
    4071: ("gen_gas", "power"),
    4070: ("gen_pumped_storage", "power"),
    1227: ("gen_other_conventional", "power"),
    1224: ("gen_nuclear", "power"),
}


class Source:
    def __init__(self, name, cfg):
        self.name = name
        self.region = cfg.get("region", "DE")
        self.weeks_back = cfg.get("weeks_back", 1)    # beim ersten Lauf so viele Wochen nachholen
        self.backfilled = False
        self.daily = cfg.get("daily", False)         # Tagessummen in VM: aus (Archiv liegt in data/web/mix_history.sqlite)
        self.daily_at = 0
        self.res = {}                                  # Filter -> verwendete Aufloesung
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "keller-pi/1.0"

    def _json(self, url):
        r = self.s.get(url, timeout=30)
        r.raise_for_status()
        time.sleep(1)
        return r.json()

    def _index(self, f):
        for res in ([self.res[f]] if f in self.res else ["quarterhour", "hour"]):
            try:
                idx = self._json(f"{BASE}/{f}/{self.region}/index_{res}.json")["timestamps"]
                self.res[f] = res
                return res, idx
            except requests.HTTPError:
                continue
        raise IOError(f"SMARD-Filter {f}: kein Index")

    def series(self):
        out = []
        # Eine Datei je Woche. Montag und Dienstag auch die alte Woche lesen: Sonntagabend kommt erst, wenn die neue Datei
        # schon da ist (sonst bliebe jede Woche dieselbe Luecke). Achtung: Korrekturen nach unten uebernimmt VictoriaMetrics
        # nicht, bei gleichem Zeitstempel bleibt der groessere Wert.
        n = max(self.weeks_back if not self.backfilled else 0, 1 if date.today().weekday() <= 1 else 0) + 1
        for f, (metric, kind) in FILTERS.items():
            try:
                res, idx = self._index(f)
                hours = 0.25 if res == "quarterhour" else 1.0
                for ts in idx[-n:]:
                    data = self._json(f"{BASE}/{f}/{self.region}/{f}_{self.region}_{res}_{ts}.json")
                    for ms, v in data.get("series", []):
                        if v is None:
                            continue
                        if kind == "price":
                            out.append((metric, ms / 1000, v / 10, "ct/kWh"))
                        else:
                            out.append((metric, ms / 1000, v / hours, "MW"))
            except Exception as e:
                log.warning("SMARD %s (%s): %s", f, metric, e)
        self.backfilled = True
        if self.daily and time.time() - self.daily_at > 6 * 3600:
            out += self.daily_series(chunks=2)
            self.daily_at = time.time()
        log.info("SMARD: %d Werte", len(out))
        return out

    def daily_series(self, chunks=None, since=None):
        """Tageswerte der Erzeugung (Aufloesung "day", amtliche SMARD-Tagessummen) fuer die Langzeit-Auswertung
        (z. B. Dunkelflauten seit 2015). Gespeichert als <metrik> = day_gen_* in MWh je Tag, Zeitstempel = Tagesbeginn.
        chunks: nur die letzten N Dateien je Filter; since: alle Dateien ab diesem Unix-Zeitpunkt (Nachladen)."""
        out = []
        for f, (metric, kind) in FILTERS.items():
            if kind != "power":
                continue
            try:
                idx = self._json(f"{BASE}/{f}/{self.region}/index_day.json")["timestamps"]
                if since is not None:
                    # die Datei vor "since" auch nehmen, sie kann noch Tage danach enthalten
                    first = max([i for i, ts in enumerate(idx) if ts / 1000 <= since] or [0])
                    idx = idx[first:]
                elif chunks:
                    idx = idx[-chunks:]
                for ts in idx:
                    data = self._json(f"{BASE}/{f}/{self.region}/{f}_{self.region}_day_{ts}.json")
                    for ms, v in data.get("series", []):
                        if v is not None and (since is None or ms / 1000 >= since - 86400):
                            out.append(("day_" + metric, ms / 1000, v, "MWh"))
            except Exception as e:
                log.warning("SMARD Tageswerte %s (%s): %s", f, metric, e)
        log.info("SMARD Tageswerte: %d Werte", len(out))
        return out

    def read(self):
        return []
