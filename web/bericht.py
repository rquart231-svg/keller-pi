"""Tagesbericht „Volt“ (Nutzerwunsch 25.12.2026): Eine Figur erklärt den letzten abgeschlossenen Tag der Energiewende.

Keine KI: feste Regeln und Satzbausteine. Das Ergebnis ist offen, der Tag kann gut oder schlecht ausgehen.

So entsteht das Urteil:
  Drei Fragen, jede gleich wichtig: Welcher Anteil kam aus Wind und Sonne? Welcher aus Kohle und Gas? Was kostete der
  Strom an der Börse? (Anteile statt Gigawatt, weil an Feiertagen wenig Strom gebraucht wird, Nutzer 26.12.) Jeder Tag bekommt je Frage 0 bis 100 Punkte: der Anteil der 365 Tage davor, die schlechter waren.
  Der Mittelwert ist die Punktzahl. Danach werden alle Tage sortiert; das Fünftel, in dem der Tag liegt, ist das Urteil
  (sehr gut, eher gut, mittelmäßig, eher schlecht, sehr schlecht).
  Alles andere zählt nicht mit.

Der Text ist kurz (Nutzerwunsch 25.12.): Urteil, dann nur die zwei bis vier Dinge, die an dem Tag wirklich auffielen
(web/highlights.py), dann ein Schlusssatz.

Daten: Vergleichstage wie bei den Dunkelflauten (energy.mix_daily). Strommix, Verbrauch, Preis und Handel des Berichtstags direkt von
SMARD (web/smard.py), sonst aus dem Speicher; Netzfrequenz aus dem Speicher, Wind je Netzgebiet von SMARD,
Netzeingriffe von netztransparenz.de (factsx.redispatch_tage), Börsenpreis der letzten zwölf Monate als Tageswerte von SMARD
(einmal am Tag geladen, liegen in DATA). Fehlt etwas, fällt das Highlight weg und der Bericht sagt es; es wird nie geschätzt.

Ältere Tage (Nutzerwunsch 26.12.): bis zu einem Jahr zurück. Sie werden erst beim Aufschlagen gerechnet und gesprochen, der Stand
steht solange unter /stand. Text und Zahlen bleiben gepackt liegen (wenige kB je Tag), Ton nur für die letzten KEEP Berichte. Hat sich
VERSION geändert (neue Regeln), wird ein Tag beim nächsten Aufschlagen neu gerechnet.

Ton: Dienst „stimme“ (Piper). Ohne Stimme läuft der Bericht stumm mit Untertiteln."""
import base64
import gzip
import hashlib
import json
import math
import os
import re
import threading
import time
from bisect import bisect_left, bisect_right
from datetime import date, datetime, timedelta, timezone

import requests
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

import energy
import factsx
import grid
import highlights
import smard
from energy import TZ
from factsx import mark
from highlights import MIN_TAGE, rang

router = APIRouter(prefix="/api/bericht")
DATA = os.environ.get("BERICHT_DIR", "/app/data/bericht")
STIMME = os.environ.get("STIMME_URL", "http://stimme:8000")
SMARD = "https://www.smard.de/app/chart_data"
SMARD_PREIS = 4169
PREIS_GRENZEN = (-50, 100)  # ct/kWh im Tagesmittel, sonst Quelle oder Einheit falsch
KEEP = 14               # so viele Berichte behalten ihren Ton (rund 0,4 MB), Text und Zahlen bleiben
ZURUECK = 365           # so weit lässt sich zurückblättern
VERSION = 3             # erhöhen, wenn sich Text oder Aufbau ändern: jeder Tag wird dann beim nächsten Aufschlagen neu gebaut
UNFERTIG = "vollständige Meldung der Netzeingriffe"
NACH_BESSERN = 3 * 3600  # geänderte Zahlen frühestens nach dieser Zeit neu sprechen lassen

TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
ORD = ["", "erste", "zweite", "dritte", "vierte", "fünfte", "sechste", "siebte", "achte", "neunte", "zehnte", "elfte", "zwölfte",
       "dreizehnte", "vierzehnte", "fünfzehnte", "sechzehnte", "siebzehnte", "achtzehnte", "neunzehnte", "zwanzigste",
       "einundzwanzigste", "zweiundzwanzigste", "dreiundzwanzigste", "vierundzwanzigste", "fünfundzwanzigste", "sechsundzwanzigste",
       "siebenundzwanzigste", "achtundzwanzigste", "neunundzwanzigste", "dreißigste", "einunddreißigste"]
STUFEN = ["sehr schlecht", "eher schlecht", "mittelmäßig", "eher gut", "sehr gut"]


# --------------------------------------------------------------------------- Zahlen
def stunden(d):
    """Länge des Kalendertags in Stunden (23, 24 oder 25)."""
    _, a, b = energy.local_day(d.isoformat())
    n = d + timedelta(days=1)
    return (datetime(n.year, n.month, n.day, tzinfo=TZ).timestamp() - a) / 3600


def smard_datei():
    try:
        with open(os.path.join(DATA, "smard_preise.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"t": 0, "preis": {}}


def smard_preise():
    """Börsenpreis je Tag (ct/kWh, Tagesmittel) von SMARD: {tag: preis}. Einmal am Tag geladen, sonst aus der Datei. Schlägt der
    Abruf fehl oder sind Werte unmöglich, gilt der alte Stand weiter und der Quellen-Wächter erfährt es. Den gespeicherten
    Stand prüft der tägliche Datencheck gegen die Viertelstundenpreise."""
    alt = smard_datei()
    reicht = min(alt["preis"], default="9999") <= (datetime.now(TZ).date() - timedelta(days=2 * ZURUECK)).isoformat()
    if (reicht and time.time() - alt["t"] < 20 * 3600) or time.time() - smard_preise.fehler < 1800:
        return alt["preis"]
    neu = dict(alt["preis"])
    try:
        basis = f"{SMARD}/{SMARD_PREIS}/DE"
        for ts in _smard(f"{basis}/index_day.json")["timestamps"][-3:]:          # eine Datei je Kalenderjahr
            for ms, v in _smard(f"{basis}/{SMARD_PREIS}_DE_day_{ts}.json").get("series", []):
                if v is None:
                    continue
                if not PREIS_GRENZEN[0] <= v / 10 <= PREIS_GRENZEN[1]:
                    raise ValueError(f"unmöglicher Tagespreis {v / 10:g} ct/kWh")
                neu[datetime.fromtimestamp(ms / 1000 + 7200, TZ).date().isoformat()] = v / 10
        mark("Tagespreise (SMARD)", True)
    except Exception as e:
        smard_preise.fehler = time.time()
        mark("Tagespreise (SMARD)", False, e)
        return alt["preis"]
    grenze = (datetime.now(TZ).date() - timedelta(days=800)).isoformat()
    neu = {d: v for d, v in neu.items() if d >= grenze}
    _schreibe(os.path.join(DATA, "smard_preise.json"), {"t": time.time(), "preis": neu})
    return neu


smard_preise.fehler = 0


def _smard(url):
    r = requests.get(url, timeout=30, headers={"User-Agent": "keller-pi/1.0"})
    r.raise_for_status()
    return r.json()


def _schreibe(datei, obj):
    os.makedirs(os.path.dirname(datei), exist_ok=True)
    roh = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    with open(datei + ".tmp", "wb") as f:
        f.write(gzip.compress(roh) if datei.endswith(".gz") else roh)
    os.replace(datei + ".tmp", datei)


def tageswerte(tag=None):
    """Je Tag (der Berichtstag und bis zu 365 Tage davor) Ø-Leistungen in GW und Kennzahlen; älteste zuerst."""
    alle = [x for x in energy.mix_daily() if x[4].get("Solar", 0) > 0]          # Solarstrom noch nicht gemeldet: Tag ist nicht fertig
    if tag:
        alle = [x for x in alle if x[0] <= tag]
    if not alle:
        return []
    letzter = alle[-1][0]
    alle = [x for x in alle if x[0] >= letzter - timedelta(days=365)]
    preise = smard_preise()
    out = []
    for d, ws, ren, quelle, cats, _ in alle:
        # Werte aus Stundenmitteln hat mix_daily fest mit 24 h gerechnet, amtliche Tagessummen haben die echte Tageslänge
        h = stunden(d) if quelle.startswith("SMARD Tageswerte") else 24
        g = lambda *k: sum(cats.get(x, 0) for x in k) / h / 1000
        out.append({**_werte(d, {k: g(k) for k in cats}, preise.get(d.isoformat())), "quelle": quelle})
    return out


def stunden_mix_tag(d):
    """Strommix je Stunde aus dem Speicher, nur mit vollständigem Solarstrom."""
    m = energy.mix(d.isoformat())
    return m["hours"] if m["hours"] and solar_voll(d, m["source"]) else []


def solar_voll(d, quelle):
    """Hat die Quelle im Speicher für jede helle Stunde des Tages Solarstrom? Nachts fehlt der Wert manchmal, das ist in Ordnung."""
    vorn = "smard_gen_" if quelle.startswith("SMARD") else "energy_charts_power_"
    _, s, e = energy.local_day(d.isoformat())
    da = set()
    for r in energy.vm_range(f'count_over_time({{__name__=~"{vorn}.*"}}[1h]) keep_metric_names', s + 3599, e, 3600):
        m = energy._cat(r["metric"]["__name__"][len("smard_" if vorn[0] == "s" else vorn):], 5 if vorn[0] == "s" else 4)
        if m and m[0] == "Solar":
            da |= {int((float(t) - s) // 3600) for t, v in r["values"] if float(v) > 0}
    # Tageslänge in der Mitte Deutschlands (7,8 bis 16,5 Stunden), Sonnenhöchststand um 11:20 Uhr Weltzeit; je eine Stunde Rand
    halb = (12.15 + 4.35 * math.sin(2 * math.pi * (d.timetuple().tm_yday - 80) / 365)) / 2 - 1
    mittag = (datetime(d.year, d.month, d.day, 11, 20, tzinfo=timezone.utc).timestamp() - s) / 3600
    return set(range(math.ceil(mittag - halb), int(mittag + halb))) <= da


def _werte(d, gw, preis):
    """Kennzahlen eines Tages aus den mittleren Leistungen je Energieträger (GW)."""
    g = lambda *k: sum(gw.get(x, 0) for x in k)
    fossil, erz = g("Braunkohle", "Steinkohle", "Gas"), g(*gw)
    return {"d": d, "wind": g("Wind"), "sonne": g("Solar"), "ws": g("Wind", "Solar"), "fossil": fossil, "erz": erz,
            "ws_pct": 100 * g("Wind", "Solar") / erz, "fossil_pct": 100 * fossil / erz, "co2": energy.co2_g_kwh(gw), "preis": preis}


def preis_tag(d):
    """Börsenpreis des Tages: Mittel, Verlauf je Stunde, Stunden unter null. None, wenn mehr als eine Stunde fehlt."""
    slots = [(x["t"], x["spot"]) for x in energy.prices(d.isoformat())["slots"]]
    da = [(t, p) for t, p in slots if p is not None]
    if len(slots) - len(da) > 4:
        return None
    std = {}
    for t, p in da:
        std.setdefault(t - t % 3600, []).append(p)
    std = [(t, sum(v) / len(v)) for t, v in sorted(std.items())]
    return {"mittel": sum(p for _, p in da) / len(da), "stunden": std, "negativ": sum(p < 0 for _, p in da) / 4}


def last_tag(d):
    """Verbrauch Deutschlands in GW: Mittel und je Stunde (Schlüssel wie im Strommix). None bei Lücken über zwei Stunden."""
    _, s, e = energy.local_day(d.isoformat())
    n = int(stunden(d) * 3600)
    for m in ("smard_load_total", "energy_charts_power_load"):
        if (energy.one(f"count_over_time({m}[{n}s])", s + n - 1) or 0) >= n / 900 - 8:
            je = energy.vm_range(f"avg_over_time({m}[1h])", s + 3599, s + n, 3600)
            return {"mittel": energy.one(f"avg_over_time({m}[{n}s])", s + n - 1) / 1000,
                    "stunden": {float(t) - 3599: float(v) / 1000 for t, v in (je[0]["values"] if je else [])}}
    return None


def netz_tag(d):
    """Eingriffe der Netzbetreiber: gedrosselte Leistung im Tagesmittel (GW), Anteil Ökostrom und die Tage davor. Gemeldet wird oft
    verspätet; solange für den Tag nichts da ist, kommt None. Nachmeldungen können den Bericht später ergänzen."""
    monate = {f"{d.year - (d.month <= i)}-{(d.month - i - 1) % 12 + 1:02d}" for i in range(13)}
    for _ in range(5):                      # je Aufruf kommen höchstens drei Monate dazu; ein älterer Tag braucht sein ganzes Jahr
        w = factsx.redispatch_tage(d)
        if d >= date.today() - timedelta(days=3) or monate <= set(factsx.rd_datei()):
            break
    x = w.get(d.isoformat())
    if not x or len(monate - set(factsx.rd_datei())) > 1:       # ein unlesbarer Monat ist erlaubt
        return None
    davor = [w[k][0] for k in sorted(w) if (d - timedelta(days=365)).isoformat() <= k < d.isoformat()]
    _, _, ende = energy.local_day(d.isoformat())
    return {"runter": x[0], "oeko": x[1], "reihe": davor + [x[0]], "vorlaeufig": time.time() < ende + 48 * 3600}


def frequenz_tag(d):
    """Netzfrequenz am Haus: tiefster und höchster Wert, Verlauf je 10 Minuten (der auffälligste Wert). Gerechnet wird mit dem Median
    je Minute und davon dem Median aus drei Minuten, damit einzelne Messfehler nie als Störung gelten.
    None, wenn mehr als ein Fünftel des Tages fehlt. Werte außerhalb 49 bis 51 Hz sind Messlücken oder Inselbetrieb."""
    _, s, _ = energy.local_day(d.isoformat())
    n = int(stunden(d) * 3600)
    res = energy.vm_range("quantile_over_time(0.5, deye_grid_frequency[1m])", s + 60, s + n, 60)
    v = [(float(t) - 60, float(x)) for t, x in (res[0]["values"] if res else []) if 49 < float(x) < 51]
    if len(v) < .8 * n / 60:
        return None
    v = [(t, sorted((a, x, b))[1]) for (_, a), (t, x), (_, b) in zip(v, v[1:], v[2:])]
    je = {}
    for t, x in v:
        k = t - (t - s) % 600
        if k not in je or abs(x - 50) > abs(je[k] - 50):
            je[k] = x
    return {"min": min(v, key=lambda z: z[1]), "max": max(v, key=lambda z: z[1]), "verlauf": [[t, round(x, 3)] for t, x in sorted(je.items())]}


def nachbarn(d):
    """Saldo je Nachbarland in GW (+ = Import). None, wenn einem Land mehr als eine Stunde fehlt: Dann könnte sogar die
    Richtung falsch sein. Tage aus dem Archiv (nicht in VictoriaMetrics) sind geprüfte Tagessummen."""
    fl = grid.day_flows(d, d)
    _, s, _ = energy.local_day(d.isoformat())
    h = stunden(d)
    n = int(h * 3600)
    zaehle = lambda sek: {x["metric"]["__name__"][len("cbpf_flow_"):]: float(x["value"][1]) for x in energy.vm_instant(
        f'count_over_time({{__name__=~"cbpf_flow_.*"}}[{sek}s]) keep_metric_names', s + n - 1)}
    tag, zuletzt = zaehle(n), zaehle(n + 3 * 86400)             # wer in den Tagen davor Werte hatte, muss auch heute da sein
    if not fl or (tag and any(tag.get(cc, 0) < n / 900 - 4 for cc in zuletzt if cc in grid.NEIGH)):
        return None
    per = {cc: (i - x) / h / 1000 for (cc, _), (i, x) in fl.items()}
    return {"saldo": sum(per.values()), "land": sorted(per.items(), key=lambda z: -z[1]), **_geld(d)}


def _geld(d):
    """Import je Stunde (GW) und Euro, je Viertelstunde mit dem Börsenpreis gerechnet: Wert des Imports (abzüglich Export) und was beim Export unter null draufgezahlt wurde.
    Leer, wenn eine Viertelstunde fehlt."""
    slots = energy.prices(d.isoformat())["slots"]
    _, s, _ = energy.local_day(d.isoformat())
    fl = energy.vm_range("cbpf_flow_sum", s, s + int(stunden(d) * 3600) - 900, 900)
    mw = {int(float(t)): float(v) for t, v in (fl[0]["values"] if fl else [])}
    if not slots or any(x["spot"] is None or int(x["t"]) not in mw for x in slots):
        return {}
    euro = [(mw[int(x["t"])], mw[int(x["t"])] * 250 * x["spot"] / 100) for x in slots]          # MW -> kWh je Viertelstunde, ct -> €
    je = {}
    for x in slots:
        je.setdefault(x["t"] - x["t"] % 3600, []).append(mw[int(x["t"])] / 1000)
    return {"stunden": {t: sum(v) / len(v) for t, v in je.items()}, "importwert": sum(e for _, e in euro), "draufgezahlt": sum(e for m, e in euro if m < 0 and e > 0)}


_NEBENAN = {}            # Tag -> (Abrufzeit, Ergebnis)


def wind_nebenan(d):
    """Windstrom des Tages je Nachbarland in Prozent des eigenen Jahresmittels, [(Name, Prozent)]. Länder ohne nennenswerten Wind
    (unter 0,2 GW im Schnitt), ohne Vergleichstage oder mit einem offenbar erst halb gemeldeten Tag (Erzeugung mit und
    ohne Wind unter 70 % der zwei Wochen davor; ohne Wind allein, weil bei Flaute auch die Summe sinkt) fehlen. None, wenn weniger als vier Länder übrig sind. Eine Stunde gemerkt, weil ein ganzes Jahr gelesen wird."""
    c = _NEBENAN.get(d)
    if c and time.time() - c[0] < 3600:
        return c[1]
    je, summe = {}, {}
    for (cc, t), cats in energy.eu_days(d - timedelta(days=365), d).items():
        if cc in grid.NEIGH and sum(cats.values()) > 0:
            je.setdefault(cc, {})[t] = cats.get("Wind", 0)
            summe.setdefault(cc, {})[t] = (sum(cats.values()), sum(cats.values()) - cats.get("Wind", 0))
    zuletzt = {(d - timedelta(days=i)).isoformat() for i in range(1, 15)}
    out = []
    for cc, w in je.items():
        heute = w.pop(d.isoformat(), None)
        m = sum(w.values()) / len(w) if len(w) >= MIN_TAGE else 0
        s = [v for t, v in summe[cc].items() if t in zuletzt]
        if heute is not None and m >= 200 * 24 and s and any(summe[cc][d.isoformat()][i] >= .7 * sum(v[i] for v in s) / len(s) for i in (0, 1)):
            out.append((energy.EU_NAMES[cc], 100 * heute / m))
    out = sorted(out, key=lambda z: z[1]) if len(out) >= 4 else None
    for t in [t for t in _NEBENAN if abs((t - d).days) > 2]:
        del _NEBENAN[t]
    _NEBENAN[d] = (time.time(), out)
    return out


# --------------------------------------------------------------------------- Vergleich und Urteil
def urteil(tage):
    """Punkte und Platz des letzten Tages unter allen Tagen (siehe Kopf der Datei). None, wenn der Vergleich fehlt."""
    fragen = [("ws_pct", 1), ("fossil_pct", -1), ("preis", -1)]
    heute = tage[-1]
    if len(tage) - 1 < MIN_TAGE:
        return None
    reihen = {}
    for k, _ in fragen:
        w = sorted(x[k] for x in tage if x[k] is not None)
        if heute[k] is not None and len(w) > MIN_TAGE:
            reihen[k] = w

    def note(x, k, richtung):
        w, n = reihen[k], len(reihen[k]) - 1
        if x[k] is None:
            return None
        return 100 * (bisect_left(w, x[k]) if richtung > 0 else sum(y > x[k] for y in w)) / n
    punkte = []
    for x in tage:
        n = [note(x, k, r) for k, r in fragen if k in reihen]
        punkte.append(None if None in n else sum(n) / len(n))
    da = sorted(p for p in punkte if p is not None)

    def stufe(p):
        """Fünftel: 0 = sehr schlecht … 4 = sehr gut."""
        return min(4, int(5 * bisect_right(da, p) / len(da)))
    eigen = punkte[-1]
    return {"punkte": round(eigen), "platz": len(da) - bisect_right(da, eigen) + 1, "von": len(da), "stufe": stufe(eigen),
            "wort": STUFEN[stufe(eigen)], "noten": {k: round(note(heute, k, r)) for k, r in fragen if k in reihen},
            "jahr": [[x["d"].isoformat(), None if p is None else round(p), None if p is None else stufe(p)] for x, p in zip(tage, punkte)]}


# --------------------------------------------------------------------------- Text
def gesprochen(t):
    """Geschriebenes für die Stimme ausschreiben (sie macht sonst nach „24.“ eine Satzpause und liest „CO₂“ falsch)."""
    t = re.sub(r"\b(den|der) (\d{1,2})\. (?=" + "|".join(MONATE) + ")", lambda m: f"{m[1]} {ORD[int(m[2])]}{'n' if m[1] == 'den' else ''} ", t)
    t = re.sub(r"(?<![\d,.:])1 Uhr", "ein Uhr", t)
    t = re.sub(r"(?<![\d,.])1 (?=Gigawatt|Cent|Gramm)", "ein ", t)
    return (t.replace("CO₂", "C O zwei").replace("Börse", "Böhrse").replace("−", "minus ").replace("Ø", "im Schnitt")
            .replace("„", "").replace("“", ""))


def _wahl(tag, *s):
    """Formulierung je Tag verschieden, aber für denselben Tag immer gleich."""
    return s[int(hashlib.sha256(tag.encode()).hexdigest(), 16) % len(s)]


def baue(tage, stunden_mix=None, preis=None, last=None, nachbar=None, netz=None, hz=None, euwind=None, region=None, zuletzt=()):
    """Alle Szenen mit Text und Zahlen. Reine Rechnung ohne Abrufe, damit sie sich testen lässt."""
    x, vorher, d = tage[-1], tage[:-1], tage[-1]["d"]
    tag, u = d.isoformat(), urteil(tage)
    laune = 0 if not u else 1 if u["stufe"] > 2 else -1 if u["stufe"] < 2 else 0
    szenen = []

    # Urteil
    name = f"{TAGE[d.weekday()]}, der {d.day}. {MONATE[d.month - 1]}"
    s = [_wahl(tag, "Hallo, ich bin Volt.", "Guten Tag, hier ist Volt.", "Volt hier.")]
    if u:
        s += [f"{name}, war ein {u['wort']}er Tag für die Energiewende.",
              "Es war sogar der beste seit einem Jahr." if u["platz"] == 1 else "Kein Tag war schlechter, ein ganzes Jahr lang." if u["platz"] == u["von"]
              else f"Platz {u['platz']} von {u['von']} Tagen."]
    else:
        s += [f"Es geht um {TAGE[d.weekday()]}, den {d.day}. {MONATE[d.month - 1]}.", "Für ein Urteil fehlen mir noch Vergleichstage."]
    szenen.append({"art": "start", "titel": "Das Urteil", "laune": laune, "saetze": s,
                   "daten": {"urteil": u and {k: u[k] for k in ("punkte", "platz", "von", "stufe", "wort")}}})

    # Was auffiel
    hl = highlights.waehle(highlights.alle(tage, stunden_mix, preis, last, nachbar, netz, hz, euwind, region), None if not laune else laune > 0, zuletzt)
    for h in hl:
        szenen.append({"art": h["art"], "titel": h["titel"], "laune": h["richtung"], "saetze": h["saetze"], "daten": h["daten"]})

    # Schluss
    w = [y["ws_pct"] for y in vorher]
    m = sum(w) / len(w) if len(w) >= MIN_TAGE else None
    mehr, weniger = sum(y > x["ws_pct"] for y in w), sum(y < x["ws_pct"] for y in w)
    selten = None
    if m and 3 <= min(mehr, weniger) <= 40:                  # wie oft es das im Jahr gibt, damit ein Tag nicht für alles steht
        selten = f"{'Weniger' if weniger < mehr else 'Mehr'} war es nur an {min(mehr, weniger)} von {len(w)} Tagen."
    elif m:
        # Vergleich mit derselben Jahreszeit: Tage, die im Kalender höchstens sechs Wochen entfernt liegen
        abstand = lambda t: min((d - t).days % 365, -(d - t).days % 365)
        nah = sorted(y["ws_pct"] for y in vorher if abstand(y["d"]) <= 42)
        if len(nah) >= 60:
            p = 100 * bisect_left(nah, x["ws_pct"]) / len(nah)
            selten = f"Für die Jahreszeit war das {'wenig' if p < 25 else 'viel' if p > 75 else 'normal'}."
    szenen.append({"art": "fazit", "titel": "Unterm Strich", "laune": laune, "saetze": [
        f"Unterm Strich kamen {highlights.zahl(x['ws_pct'])} Prozent des Stroms aus Wind und Sonne" + (f", üblich sind {highlights.zahl(m)}." if m else "."),
        *([selten] if selten else []),
        _wahl(tag, "Das war's von mir.", "Das war der Tag.")],
        "daten": {"noten": u and u["noten"], "jahr": u and u["jahr"], "wort": u and u["wort"], "ws_pct": round(x["ws_pct"]), "ws_mittel": m and round(m)}})

    fehlt = [n for n, da in (("Strommix je Stunde", stunden_mix), ("Verbrauch", last), ("Börsenpreis", preis), ("Nachbarländer", nachbar),
                             ("Netzeingriffe", netz), ("Netzfrequenz", hz), ("Wind der Nachbarländer", euwind), ("Wind je Region", region)) if not da]
    if netz and netz.get("vorlaeufig") and not any(z["art"] == "netz" for z in szenen):
        fehlt.append(UNFERTIG)          # kommt später, der Bericht wird dann ergänzt
    if u and preis and "preis" not in u["noten"]:
        fehlt.append("Preisvergleich mit dem Jahr")
    return {"tag": tag, "version": VERSION, "wort": u and u["wort"], "stufe": u and u["stufe"], "platz": u and u["platz"],
            "von": u and u["von"], "szenen": szenen, "themen": [h["thema"] for h in hl], "fehlt": fehlt, "vergleichstage": len(vorher),
            "werte": {k: x[k] and round(x[k], 1) for k in ("wind", "sonne", "fossil")} | {"preis": preis and round(preis["mittel"], 1)}}


def rechne(tag=None, fort=lambda prozent, text: None):
    """Zahlen holen und Bericht bauen; None ohne Daten. Einzelne Quellen dürfen fehlen, der Strommix nicht. Ohne tag: gestern, sonst
    der jüngste Tag mit Daten. fort meldet den Fortschritt."""
    def hole(fn, *a):
        try:
            return fn(*a)
        except Exception as e:
            print("bericht:", fn.__name__, e, flush=True)
            return None
    fort(5, "Ein Jahr zum Vergleich laden")
    tage = tageswerte(tag)
    ziel = tag or datetime.now(TZ).date() - timedelta(days=1)
    fort(20, "Strom, Verbrauch, Preis und Handel bei SMARD holen")
    s = _smard_tag(ziel) or {}
    if s.get("mix") and (not tage or tage[-1]["d"] < ziel):
        tage.append({"d": ziel})                            # der Speicher hat den Tag noch nicht
    for _ in range(3):
        if not tage or (tag and tage[-1]["d"] != tag):
            return None
        d = tage[-1]["d"]
        if d != ziel:
            s = _smard_tag(d) or {}
        if s.get("mix"):
            gw = {}
            for h in s["mix"]:
                for k, v in h["mw"].items():
                    gw[k] = gw.get(k, 0) + v / 1000 / len(s["mix"])
            tage[-1] = _werte(d, gw, None)
            break
        # Ohne SMARD zählt der Speicher: amtliche Tagessummen immer, Stundenwerte nur mit vollständig gemeldetem Solarstrom
        if tage[-1]["quelle"].startswith("SMARD Tageswerte") or hole(solar_voll, d, tage[-1]["quelle"]):
            break
        tage.pop()
    else:
        return None
    tage = [y for y in tage if y["d"] >= d - timedelta(days=365)]
    x = tage[-1]
    fort(35, "Fehlende Zahlen ergänzen")
    preis, last, nachbar = s.get("preis") or hole(preis_tag, d), s.get("last") or hole(last_tag, d), s.get("nachbar") or hole(nachbarn, d)
    std = s.get("mix") or hole(stunden_mix_tag, d) or []
    fort(42, "Eingriffe ins Netz prüfen")
    netz = hole(netz_tag, d)
    fort(48, "Netzfrequenz auswerten")
    hz = hole(frequenz_tag, d)
    fort(52, "Wind in den Regionen und bei den Nachbarn vergleichen")
    euwind, region = hole(wind_nebenan, d), hole(region_tag, d, x["wind"])
    x["preis"] = preis and preis["mittel"]                  # Berichtstag immer aus denselben Viertelstunden wie die Grafik
    fort(58, "Text schreiben")
    return baue(tage, std if len(std) >= stunden(d) - 1 else [], preis, last, nachbar, netz, hz, euwind, region,
                [(lade((d - timedelta(days=i)).isoformat()) or {}).get("themen", []) for i in (1, 2)])


def _smard_tag(d):
    try:
        w = smard.tag(d)
        mark("Tagesdaten (SMARD)", True)
        return w
    except Exception as e:
        mark("Tagesdaten (SMARD)", False, e)
        return None


def region_tag(d, wind):
    try:
        w = smard.regionen(d, wind)
        mark("Wind je Region (SMARD)", not smard.zonen.fehler or time.time() - smard.zonen.fehler > 1800, "Abruf fehlgeschlagen")
        return w
    except Exception as e:
        mark("Wind je Region (SMARD)", False, e)
        return None


# --------------------------------------------------------------------------- Ton und Ablage
def _datei(tag, endung):
    return os.path.join(DATA, f"{tag}.{endung}")


def lade(tag):
    """Gespeicherter Bericht oder None. "ton" gilt nur, solange die Tondatei noch da ist."""
    for endung in ("json.gz", "json"):              # .json: Berichte aus den ersten beiden Fassungen
        try:
            with open(_datei(tag, endung), "rb") as f:
                roh = f.read()
            b = json.loads(gzip.decompress(roh) if endung == "json.gz" else roh)
            return {**b, "ton": b["ton"] and os.path.exists(_datei(f"{tag}-{b['kennung']}", "mp3"))}
        except (OSError, ValueError, EOFError):
            continue
    return None


def vorhanden():
    try:
        return sorted({n[:10] for n in os.listdir(DATA) if re.fullmatch(r"\d{4}-\d\d-\d\d\.json(\.gz)?", n)})
    except OSError:
        return []


def saetze(b):
    """Alle Sätze in Sprechreihenfolge, längere Pause nach jeder Szene."""
    return [{"text": gesprochen(t), "pause": .9 if i == len(z["saetze"]) - 1 else .28} for z in b["szenen"] for i, t in enumerate(z["saetze"])]


def kennung(b):
    return hashlib.sha256(json.dumps([s["text"] for s in saetze(b)]).encode()).hexdigest()[:12]


def stumm(s):
    """Zeiten ohne Stimme: rund 14 Zeichen je Sekunde, damit die Untertitel lesbar bleiben."""
    t, z = 0.0, []
    for x in s:
        n = max(1.6, len(x["text"]) / 14)
        z.append([round(t, 2), round(t + n, 2)])
        t += n + x["pause"]
    return {"zeiten": z, "dauer": round(t, 2), "mund": None, "fps": 25}


def vertone(b, fort=lambda prozent, text: None):
    """Ton holen -> (mp3 oder None, Zeiten). Ein Fehler der Stimme verhindert den Bericht nicht."""
    s, fertig = saetze(b), threading.Event()

    def mitlesen():                                 # der Dienst sagt, wie viele Sätze schon gesprochen sind
        while not fertig.wait(.7):
            try:
                n = requests.get(f"{STIMME}/stand", timeout=3).json()["fertig"]
                fort(60 + 38 * min(1, n / len(s)), f"Text einsprechen, Satz {min(n + 1, len(s))} von {len(s)}")
            except Exception:
                pass
    fort(60, "Text einsprechen")
    threading.Thread(target=mitlesen, daemon=True).start()
    try:
        r = requests.post(f"{STIMME}/sprich", json={"saetze": s}, timeout=1000)
        r.raise_for_status()
        j = r.json()
        if len(j["zeiten"]) != len(s):
            raise ValueError("Anzahl der Sätze passt nicht")
        mp3 = base64.b64decode(j.pop("mp3"))
        mark("Stimme (Tagesbericht)", True)
        return mp3, j
    except Exception as e:
        mark("Stimme (Tagesbericht)", False, e)
        return None, stumm(s)
    finally:
        fertig.set()


_ARBEIT = threading.Lock()  # immer nur ein Bericht gleichzeitig (der Dienst „stimme“ nimmt auch nur einen Auftrag)


def schritt():
    """Jüngsten Tag bauen, danach den Tag davor noch einmal prüfen: Netzeingriffe und andere Zahlen werden oft später gemeldet."""
    with _ARBEIT:
        b = rechne()
        if not b:
            return
        _bauen(b)
        davor = date.fromisoformat(b["tag"]) - timedelta(days=1)
        if lade(davor.isoformat()):
            b = rechne(davor)
            if b:
                _bauen(b)
        _aufraeumen()


def _aufraeumen():
    """Ton nur für die beiden jüngsten Tage und die zuletzt gesprochenen, zusammen KEEP. Text und Zahlen gut ein Jahr."""
    neu = vorhanden()[-2:]
    mp3 = sorted((n for n in os.listdir(DATA) if n[:10] not in neu and re.fullmatch(r"\d{4}-\d\d-\d\d-[0-9a-f]{12}\.mp3", n)), key=lambda n: os.path.getmtime(os.path.join(DATA, n)))
    alt = (date.today() - timedelta(days=ZURUECK + 40)).isoformat()
    for n in mp3[:2 - KEEP] + [n for n in os.listdir(DATA) if re.match(r"\d{4}-\d\d-\d\d", n) and n < alt]:
        if os.path.exists(os.path.join(DATA, n)):
            os.remove(os.path.join(DATA, n))


# --------------------------------------------------------------------------- Ältere Tage auf Abruf
_STAND = {}                 # Tag -> {"prozent", "text", "fertig", "t"}
_WUNSCH = []                # höchstens ein wartender Tag: der zuletzt aufgeschlagene


def _aktuell(tag):
    """Gespeicherter Bericht, wenn er zu den heutigen Regeln passt, Ton hat und nichts fehlt, das noch kommen kann. Oder wenn er gerade
    erst fertig wurde: Dann gilt er zehn Minuten, auch ohne Ton."""
    b = lade(tag)
    if not b or _frisch(tag):
        return b
    lange = time.time() - b.get("geprueft", b["t"]) > 86400 and set(b["fehlt"]) - {"Netzfrequenz"}         # die Frequenz misst nur das eigene Haus
    return b if b["version"] == VERSION and b["ton"] and not lange else None


def _frisch(tag):
    s = _STAND.get(tag)
    return s and s["fertig"] and time.time() - s["t"] < 600


_HAKEN = threading.Lock()   # schützt _STAND, _WUNSCH und _ARBEITER
_ARBEITER = {"an": False}


def _bestelle(tag):
    with _HAKEN:
        if tag in _STAND and not _STAND[tag]["fertig"]:
            return
        for alt in _WUNSCH + [t for t, s in _STAND.items() if s["fertig"] and time.time() - s["t"] > 3600]:
            _STAND.pop(alt, None)
        _WUNSCH[:] = [tag]
        _STAND[tag] = {"prozent": 0, "text": "Volt spricht noch einen anderen Tag ein" if _ARBEIT.locked() else "Gleich geht es los",
                       "fertig": False, "t": time.time()}
        if not _ARBEITER["an"]:
            _ARBEITER["an"] = True
            threading.Thread(target=_erledige, daemon=True, name="bericht-alt").start()


def _erledige():
    """Wünsche nacheinander abarbeiten, bis keiner mehr wartet."""
    while True:
        with _ARBEIT:
            with _HAKEN:
                if not _WUNSCH:
                    _ARBEITER["an"] = False
                    return
                tag = _WUNSCH.pop()
                s = _STAND[tag]

            def fort(prozent, text):
                if not s["fertig"]:
                    s.update(prozent=max(s["prozent"], round(prozent)), text=text)
            try:
                b = lade(tag)
                if not b or b["version"] != VERSION or b["fehlt"]:
                    b = rechne(date.fromisoformat(tag), fort) or b
                if b:
                    _bauen(b, fort)
                    _ablage(tag, {**lade(tag), "geprueft": time.time()})
                    _aufraeumen()
            except Exception as e:
                print("bericht:", tag, e, flush=True)
            s.update(prozent=100, text="Fertig" if lade(tag) else "Für diesen Tag reichen die Daten nicht", fertig=True, t=time.time())


def _bauen(b, fort=lambda prozent, text: None):
    """Neu ablegen und sprechen lassen, wenn es den Tag noch nicht gibt, die Zahlen nachgebessert wurden oder der Ton noch fehlt."""
    alt = lade(b["tag"])
    k = kennung(b)
    if alt and alt["version"] == VERSION:
        if [x for x in b["fehlt"] if x not in alt["fehlt"] and x != UNFERTIG]:
            b, k = alt, alt["kennung"]                           # eine Quelle fällt gerade aus: der vollständigere Bericht bleibt
        if alt["kennung"] == k and any(alt[x] != b[x] for x in ("fehlt", "szenen")):
            _ablage(b["tag"], {**alt, **json.loads(json.dumps(b))})     # gleicher Text: Ton behalten, Zahlen und Hinweise erneuern
        if alt["ton"] and (alt["kennung"] == k or time.time() - alt["t"] < NACH_BESSERN):
            return
    if not alt or (alt["kennung"] != k and not alt["ton"]):     # sofort stumm zeigen; ein vertonter Bericht bleibt, bis der neue Ton da ist
        _ablegen(b, k, None, stumm(saetze(b)))
    mp3, zeiten = vertone(b, fort)
    if mp3:
        _ablegen(b, k, mp3, zeiten)
        for n in os.listdir(DATA):                  # Ton der vorigen Fassung
            if n.startswith(b["tag"] + "-") and n != f"{b['tag']}-{k}.mp3":
                os.remove(os.path.join(DATA, n))


def _ablegen(b, k, mp3, zeiten):
    os.makedirs(DATA, exist_ok=True)
    if mp3:                                         # Name mit Kennung: Text und Ton passen immer zusammen
        with open(_datei(f"{b['tag']}-{k}", "mp3"), "wb") as f:
            f.write(mp3)
    _ablage(b["tag"], {**b, **zeiten, "kennung": k, "t": time.time(), "ton": bool(mp3)})


def _ablage(tag, b):
    _schreibe(_datei(tag, "json.gz"), b)
    if os.path.exists(_datei(tag, "json")):
        os.remove(_datei(tag, "json"))


def _loop():
    time.sleep(60)
    while True:
        try:
            schritt()
        except Exception as e:
            print("bericht:", e, flush=True)
        time.sleep(900)


def start():
    threading.Thread(target=_loop, daemon=True, name="bericht").start()


@router.get("")
def bericht(tag: str | None = None):
    """Bericht des Tages (Standard: jüngster) mit Szenen, Zeiten und Mundbewegung."""
    alle = vorhanden()
    if not alle:
        raise HTTPException(404, "Noch kein Bericht vorhanden")
    # jüngster Tag nach den heutigen Regeln; nach einer Änderung gilt kurz noch der alte Bericht
    neu = date.fromisoformat(alle[-1])
    neu = next((t for t in (neu - timedelta(days=i) for i in range(4)) if (lade(t.isoformat()) or {}).get("version") == VERSION), neu)
    try:
        t = date.fromisoformat(tag) if tag else neu
    except ValueError:
        raise HTTPException(404, "Kein Datum")
    erster = neu - timedelta(days=ZURUECK)
    if not erster <= t <= neu:
        raise HTTPException(404, "So weit reicht der Bericht nicht")
    tag = t.isoformat()
    kopf = {"tag": tag, "zurueck": (t - timedelta(days=1)).isoformat() if t > erster else None,
            "vor": (t + timedelta(days=1)).isoformat() if t < neu else None, "erster": erster.isoformat(), "letzter": neu.isoformat(),
            "wartet": neu < datetime.now(TZ).date() - timedelta(days=1)}
    b = lade(tag) if t == neu else _aktuell(tag)            # um den jüngsten Tag kümmert sich schritt()
    if not b:
        if not _frisch(tag):
            _bestelle(tag)
        return {**kopf, "arbeit": stand(tag)}
    return {**b, **kopf, "mp3": f"api/bericht/ton/{tag}-{b['kennung']}.mp3" if b["ton"] else None}


@router.get("/stand")
def stand(tag: str):
    """Wie weit ist ein älterer Tag, der gerade gerechnet und gesprochen wird?"""
    return _STAND.get(tag) or {"prozent": 100, "text": "", "fertig": True}


@router.get("/kurz")
def kurz():
    """Kurzfassung ohne Text: Tag, Urteil und Kennzahlen (die offene Seite erkennt daran einen neuen Bericht)."""
    b = bericht()
    return {k: b[k] for k in ("tag", "wort", "stufe", "platz", "von", "werte", "mp3", "dauer")}


@router.get("/ton/{name}")
def ton(name: str):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d-[0-9a-f]{12}\.mp3", name) or not os.path.exists(os.path.join(DATA, name)):
        raise HTTPException(404, "Kein Ton")
    return FileResponse(os.path.join(DATA, name), media_type="audio/mpeg", headers={"Cache-Control": "max-age=604800"})
