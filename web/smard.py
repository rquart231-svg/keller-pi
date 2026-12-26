"""SMARD (Bundesnetzagentur) direkt für den Tagesbericht: ein ganzer Tag mit einem Abruf und der Wind je Netzgebiet.

Warum nicht nur die gespeicherten Messwerte: Der Sammler lädt Preis und Grenzflüsse von Energy-Charts. Fällt die Seite aus (wie am
25.12.2026), fehlten sie im Bericht. SMARD hat dieselben Zahlen amtlich, auch für alte Tage, und den Handel je Nachbarland dazu.
Offene Daten (CC BY 4.0). Einheiten hier: GW, ct/kWh, Euro."""
import io
import json
import os
import time
import zipfile
from datetime import date, datetime, timedelta

import requests

from energy import TZ

ABRUF = "https://www.smard.de/nip-download-manager/nip/download/market-data"
TABELLE = "https://www.smard.de/app/chart_data"
ERZEUGUNG = {"Wind Onshore": "Wind", "Wind Offshore": "Wind", "Photovoltaik": "Solar", "Biomasse": "Biomasse", "Wasserkraft": "Wasser",
             "Sonstige Erneuerbare": "Wasser", "Erdgas": "Gas", "Steinkohle": "Steinkohle", "Braunkohle": "Braunkohle",
             "Pumpspeicher": "Pumpspeicher", "Kernenergie": "Kernkraft", "Sonstige Konventionelle": "Sonstige"}
PFLICHT = ("Wind Onshore", "Wind Offshore", "Photovoltaik", "Biomasse", "Wasserkraft", "Erdgas", "Steinkohle", "Braunkohle")   # leer = noch nicht gemeldet
LAND = {"Niederlande": "nl", "Schweiz": "ch", "Dänemark": "dk", "Tschechien": "cz", "Luxemburg": "lu", "Schweden": "se", "Österreich": "at",
        "Frankreich": "fr", "Polen": "pl", "Norwegen": "no", "Belgien": "be"}
MODULE = [8004169, 5000410, 1004066, 1001226, 1001225, 1004067, 1004068, 1001228, 1001224, 1001223, 1004069, 1004071, 1004070, 1001227,
          22004629, 22004722, 22004724, 22004404, 22004409, 22004545, 22004546, 22004548, 22004550, 22004551, 22004552, 22004405, 22004547,
          22004403, 22004406, 22004407, 22004408, 22004410, 22004412, 22004549, 22004553, 22004998, 22004712]
ZONEN_DATEI = os.path.join(os.environ.get("BERICHT_DIR", "/app/data/bericht"), "smard_zonen.json")
ZONEN = {"50Hertz": ("on", "off", "last", "pv", "bio", "wasser"), "TenneT": ("on", "off"), "Amprion": ("on",), "TransnetBW": ("on",)}
FILTER = {"on": 4067, "off": 1225, "last": 410, "pv": 4068, "bio": 4066, "wasser": 1226}
_TAG = {}                       # Tag -> (Abrufzeit, Ergebnis)


def _zahl(s):
    s = s.strip()
    return None if s in ("", "-") else float(s.replace(".", "").replace(",", "."))


def _spalten(text):
    """CSV-Tabelle -> {Spaltenname ohne Einheit: [Werte in Zeilenfolge]}. Die Zeilen folgen der echten Zeit, auch bei Zeitumstellung."""
    z = [x.split(";") for x in text.lstrip("\ufeff").strip().splitlines()]
    return {name.split(" [")[0]: [_zahl(r[i]) if i < len(r) else None for r in z[1:]] for i, name in enumerate(z[0]) if i > 1}


def lies(roh, d):
    """Antwort des Abrufs -> {"mix", "last", "preis", "nachbar"}; was lückenhaft ist, ist None."""
    s = datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp()
    n = d + timedelta(days=1)
    viertel = round((datetime(n.year, n.month, n.day, tzinfo=TZ).timestamp() - s) / 900)
    sp = {}
    with zipfile.ZipFile(io.BytesIO(roh)) as z:
        for name in z.namelist():
            sp.update(_spalten(z.read(name).decode("utf-8")))
    voll = lambda k: len(sp.get(k) or []) == viertel and None not in sp[k]
    std = lambda w: [(s + i * 900, sum(w[i:i + 4]) / 4) for i in range(0, viertel, 4)]
    out = {"mix": None, "last": None, "preis": None, "nachbar": None}

    if all(voll(k) for k in PFLICHT) and any(sp["Photovoltaik"]):
        je = {}
        for k, ziel in ERZEUGUNG.items():
            if len(sp.get(k) or []) == viertel:
                for t, v in std([(x or 0) * 4 for x in sp[k]]):         # MWh je Viertelstunde -> MW
                    h = je.setdefault(t, {})
                    h[ziel] = h.get(ziel, 0) + v
        out["mix"] = [{"t": t, "mw": mw} for t, mw in sorted(je.items())]
    if voll("Netzlast"):
        w = [x * 4 / 1000 for x in sp["Netzlast"]]
        out["last"] = {"mittel": sum(w) / viertel, "stunden": dict(std(w))}
    p = sp.get("Deutschland/Luxemburg")
    if voll("Deutschland/Luxemburg") and all(-50 <= x / 10 <= 400 for x in p):
        p = [x / 10 for x in p]                                          # €/MWh -> ct/kWh
        out["preis"] = {"mittel": sum(p) / viertel, "stunden": std(p), "negativ": sum(x < 0 for x in p) / 4}
    if voll("Nettoexport"):
        imp = [-x * 4 / 1000 for x in sp["Nettoexport"]]                 # + = Import, GW
        land = {cc: sum(-(a or 0) - (b or 0) for a, b in zip(sp[f"{x} (Export)"], sp[f"{x} (Import)"])) * 4 / 1000 / viertel
                for x, cc in LAND.items() if f"{x} (Export)" in sp and f"{x} (Import)" in sp}
        r = {"saldo": sum(imp) / viertel, "land": sorted(land.items(), key=lambda z: -z[1]), "stunden": dict(std(imp))}
        if land and abs(sum(land.values()) - r["saldo"]) < .3:           # Länder und Saldo müssen zusammenpassen
            if out["preis"]:
                euro = [(m, m * 1e6 / 4 * v / 100) for m, v in zip(imp, p)]                  # GW -> kWh je Viertelstunde, ct -> €
                r |= {"importwert": sum(e for _, e in euro), "draufgezahlt": sum(e for m, e in euro if m < 0 and e > 0)}
            out["nachbar"] = r
    return out


def tag(d):
    """Alles für einen Tag. Fertige Tage bleiben eine Stunde gemerkt, unvollständige zehn Minuten."""
    c = _TAG.get(d)
    if c and time.time() - c[0] < (3600 if all(c[1].values()) else 600):
        return c[1]
    n = d + timedelta(days=1)
    ms = lambda x: int(datetime(x.year, x.month, x.day, tzinfo=TZ).timestamp() * 1000)
    r = requests.post(ABRUF, timeout=60, headers={"User-Agent": "keller-pi/1.0"}, json={"request_form": [{
        "format": "CSV", "moduleIds": MODULE, "region": "DE", "timestamp_from": ms(d), "timestamp_to": ms(n), "type": "discrete",
        "language": "de", "resolution": "quarterhour"}]})
    r.raise_for_status()
    out = lies(r.content, d)
    while len(_TAG) > 5:
        del _TAG[min(_TAG, key=lambda k: _TAG[k][0])]
    _TAG[d] = (time.time(), out)
    return out


# --------------------------------------------------------------------------- Wind je Netzgebiet, Tageswerte
def zonen_datei():
    try:
        with open(ZONEN_DATEI) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"t": 0, "werte": {}}


def zonen(d):
    """{"50Hertz on": {tag: GW}, ...} der letzten gut zwei Jahre. Höchstens alle sechs Stunden neu, bis Tag d da ist alle halbe Stunde.
    Schlägt der Abruf fehl, gilt der alte Stand."""
    alt = zonen_datei()
    da = d.isoformat() in alt["werte"].get("50Hertz on", {})
    if time.time() - alt["t"] < (6 * 3600 if da else 1800) or time.time() - zonen.fehler < 1800:
        return alt["werte"]
    neu = {}
    try:
        ses = requests.Session()
        ses.headers["User-Agent"] = "keller-pi/1.0"

        def hole(url):
            r = ses.get(f"{TABELLE}/{url}", timeout=30)
            r.raise_for_status()
            time.sleep(.1)
            return r.json()
        for z, arten in ZONEN.items():
            for a in arten:
                k, f = f"{z} {a}", FILTER[a]
                w = dict(alt["werte"].get(k, {}))
                for ts in hole(f"{f}/{z}/index_day.json")["timestamps"][-1 if w and date.today().timetuple().tm_yday > 14 else -3:]:   # eine Datei je Jahr
                    for t, v in hole(f"{f}/{z}/{f}_{z}_day_{ts}.json").get("series", []):
                        if v is not None:
                            tg = datetime.fromtimestamp(t / 1000 + 7200, TZ).date()
                            w[tg.isoformat()] = round(v / _stunden(tg) / 1000, 3)
                grenze = (date.today() - timedelta(days=800)).isoformat()
                neu[k] = {t: v for t, v in w.items() if t >= grenze}
    except Exception:
        zonen.fehler = time.time()
        if not alt["werte"]:
            raise
        return alt["werte"]
    os.makedirs(os.path.dirname(ZONEN_DATEI), exist_ok=True)
    with open(ZONEN_DATEI + ".tmp", "w") as f:
        json.dump({"t": time.time(), "werte": neu}, f, separators=(",", ":"))
    os.replace(ZONEN_DATEI + ".tmp", ZONEN_DATEI)
    return neu


zonen.fehler = 0


def _stunden(d):
    n = d + timedelta(days=1)
    return (datetime(n.year, n.month, n.day, tzinfo=TZ).timestamp() - datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp()) / 3600


GEBIET = [("Osten", "50Hertz on"), ("Ostsee", "50Hertz off"), ("Nordsee", "TenneT off"), ("Nord bis Bayern", "TenneT on"),
          ("Westen", "Amprion on"), ("Südwesten", "TransnetBW on")]


def regionen(d, wind=None):
    """Wind des Tages je Gebiet im Verhältnis zu den 365 Tagen davor. Brandenburg gehört zum Netzgebiet 50Hertz („Osten“), eigene
    Zahlen nur für Brandenburg gibt es nicht. wind: Wind in ganz Deutschland (GW); passt die Summe der Gebiete nicht dazu, ist der Tag
    noch nicht fertig gemeldet und es kommt None.
    -> {"land": [(Name, Prozent)], "wind": GW im Osten, "faktor": so viel mal so viele Windräder hätte der Osten für sich gebraucht}"""
    w, t = zonen(d), d.isoformat()
    von = (d - timedelta(days=365)).isoformat()
    if any(t not in w.get(k, {}) for _, k in GEBIET):
        return None
    if wind is not None and abs(sum(w[k][t] for _, k in GEBIET) - wind) > max(.5, .08 * wind):
        return None
    land = []
    for name, k in GEBIET:
        r = [v for x, v in w[k].items() if von <= x < t]
        if len(r) < 300 or not sum(r):
            return None
        land.append((name, 100 * w[k][t] * len(r) / sum(r)))
    o = {a: w.get(f"50Hertz {a}", {}).get(t) for a in ZONEN["50Hertz"]}
    faktor = None
    if None not in o.values() and o["on"] > 0:
        faktor = max(0, o["last"] - o["off"] - o["pv"] - o["bio"] - o["wasser"]) / o["on"]
    return {"land": land, "wind": o["on"], "faktor": faktor}
