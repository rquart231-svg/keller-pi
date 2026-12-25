"""Tagesbericht „Volt“ (Nutzerwunsch 25.12.2026): Eine Figur erklärt den letzten abgeschlossenen Tag der Energiewende.

Keine KI: feste Regeln und Satzbausteine. Das Ergebnis ist offen, der Tag kann gut oder schlecht ausgehen.

So entsteht das Urteil:
  Drei Fragen, jede gleich wichtig: Wie viel kam aus Wind und Sonne? Wie viel Kohle und Gas war nötig? Was kostete der
  Strom an der Börse? Jeder Tag bekommt je Frage 0 bis 100 Punkte: der Anteil der 365 Tage davor, die schlechter waren.
  Der Mittelwert ist die Punktzahl. Danach werden alle Tage sortiert; das Fünftel, in dem der Tag liegt, ist das Urteil
  (sehr gut, gut, mittelmäßig, schlecht, sehr schlecht).
  Import, CO2 und Verbrauch werden genannt, zählen aber nicht mit.

Daten: Strommix je Tag wie bei den Dunkelflauten (energy.mix_daily), Grenzflüsse (grid.day_flows), Börsenpreis der
letzten zwölf Monate als Tageswerte von SMARD (einmal am Tag geladen, liegen in DATA). Fehlt etwas, fällt die
Szene oder der Vergleich weg und der Bericht sagt es; es wird nie geschätzt.

Ton: Dienst „stimme“ (Piper). Text, Ton und Mundbewegung liegen zusammen je Tag in DATA (KEEP Tage). Ohne Stimme läuft der
Bericht stumm mit Untertiteln."""
import base64
import hashlib
import json
import os
import re
import threading
import time
from bisect import bisect_left, bisect_right
from datetime import date, datetime, timedelta

import requests
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

import energy
import grid
from energy import TZ
from factsx import mark

router = APIRouter(prefix="/api/bericht")
DATA = os.environ.get("BERICHT_DIR", "/app/data/bericht")
STIMME = os.environ.get("STIMME_URL", "http://stimme:8000")
SMARD = "https://www.smard.de/app/chart_data"
SMARD_PREIS = 4169
PREIS_GRENZEN = (-50, 100)  # ct/kWh im Tagesmittel, sonst Quelle oder Einheit falsch
KEEP = 14               # so viele Berichte bleiben zum Zurückblättern
MIN_TAGE = 300          # weniger Vergleichstage: kein Vergleich mit dem Jahr
VERSION = 1             # erhöhen, wenn sich Text oder Aufbau ändern: der jüngste Bericht wird neu gebaut
NACH_BESSERN = 3 * 3600  # geänderte Zahlen frühestens nach dieser Zeit neu sprechen lassen

TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
ORD = ["", "erste", "zweite", "dritte", "vierte", "fünfte", "sechste", "siebte", "achte", "neunte", "zehnte", "elfte", "zwölfte",
       "dreizehnte", "vierzehnte", "fünfzehnte", "sechzehnte", "siebzehnte", "achtzehnte", "neunzehnte", "zwanzigste",
       "einundzwanzigste", "zweiundzwanzigste", "dreiundzwanzigste", "vierundzwanzigste", "fünfundzwanzigste", "sechsundzwanzigste",
       "siebenundzwanzigste", "achtundzwanzigste", "neunundzwanzigste", "dreißigste", "einunddreißigste"]
STUFEN = ["sehr schlecht", "schlecht", "mittelmäßig", "gut", "sehr gut"]
# Länder mit Artikel: „aus der Schweiz“, „nach Frankreich“
AUS = {"ch": "der Schweiz", "nl": "den Niederlanden"}
NACH = {"ch": "in die Schweiz", "nl": "in die Niederlande"}


# --------------------------------------------------------------------------- Zahlen
def zahl(v, d=0):
    """Deutsche Schreibweise, ohne „-0“."""
    s = f"{v:,.{d}f}".replace(",", "x").replace(".", ",").replace("x", ".")
    return s[1:] if s.startswith("-") and not re.search("[1-9]", s) else s


def gw(v):
    return zahl(v, 0 if abs(v) >= 9.95 else 1)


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
    if time.time() - alt["t"] < 20 * 3600 or time.time() - smard_preise.fehler < 1800:
        return alt["preis"]
    neu = dict(alt["preis"])
    try:
        basis = f"{SMARD}/{SMARD_PREIS}/DE"
        for ts in _smard(f"{basis}/index_day.json")["timestamps"][-2:]:          # eine Datei je Kalenderjahr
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
    with open(datei + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(datei + ".tmp", datei)


def tageswerte(tag=None):
    """Je Tag (der Berichtstag und bis zu 365 Tage davor) Ø-Leistungen in GW und Kennzahlen; älteste zuerst."""
    alle = energy.mix_daily()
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
        out.append({"d": d, "wind": g("Wind"), "sonne": g("Solar"), "ws": g("Wind", "Solar"), "fossil": g("Braunkohle", "Steinkohle", "Gas"),
                    "erz": g(*cats), "ws_pct": ws, "co2": energy.co2_g_kwh(cats),
                    "preis": preise.get(d.isoformat())})
    return out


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
    """Ø Verbrauch Deutschlands in GW aus den gespeicherten Viertelstunden, None bei Lücken über zwei Stunden."""
    _, s, e = energy.local_day(d.isoformat())
    n = int(stunden(d) * 3600)
    for m in ("smard_load_total", "energy_charts_power_load"):
        if (energy.one(f"count_over_time({m}[{n}s])", s + n - 1) or 0) >= n / 900 - 8:
            return energy.one(f"avg_over_time({m}[{n}s])", s + n - 1) / 1000
    return None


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
    return {"saldo": sum(per.values()), "land": sorted(per.items(), key=lambda z: -z[1])}


# --------------------------------------------------------------------------- Vergleich und Urteil
def rang(werte, v):
    """Von 100 Vergleichstagen lagen so viele unter v. None bei zu wenigen Tagen."""
    werte = sorted(x for x in werte if x is not None)
    if v is None or len(werte) < MIN_TAGE:
        return None
    return 100 * bisect_left(werte, v) / len(werte)


def urteil(tage):
    """Punkte und Platz des letzten Tages unter allen Tagen (siehe Kopf der Datei). None, wenn der Vergleich fehlt."""
    fragen = [("ws", 1), ("fossil", -1), ("preis", -1)]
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


def saison(tage, k):
    """Rang des letzten Tages unter den Tagen derselben Jahreszeit (± 3 Wochen). None bei unter 20 Tagen."""
    d = tage[-1]["d"]
    w = [x[k] for x in tage[:-1] if min((d - x["d"]).days, abs(365 - (d - x["d"]).days)) <= 21]
    return 100 * sum(v < tage[-1][k] for v in w) / len(w) if len(w) >= 20 else None


# --------------------------------------------------------------------------- Text
def gesprochen(t):
    """Geschriebenes für die Stimme ausschreiben (sie macht sonst nach „24.“ eine Satzpause und liest „CO₂“ falsch)."""
    t = re.sub(r"\bden (\d{1,2})\. (?=" + "|".join(MONATE) + ")", lambda m: f"den {ORD[int(m[1])]}n ", t)
    t = re.sub(r"(?<![\d,.:])1 Uhr", "ein Uhr", t)
    t = re.sub(r"(?<![\d,.])1 (?=Gigawatt|Cent|Gramm)", "ein ", t)
    return (t.replace("CO₂", "C O zwei").replace("Börse", "Böhrse").replace("−", "minus ").replace("Ø", "im Schnitt")
            .replace("„", "").replace("“", ""))


class Text:
    """Sammelt Szenen und Sätze. wahl(): Formulierung je Tag verschieden, aber für denselben Tag immer gleich."""

    def __init__(self, tag):
        self.tag, self.n, self.szenen = tag, 0, []

    def wahl(self, *s):
        self.n += 1
        return s[int(hashlib.sha256(f"{self.tag}/{self.n}".encode()).hexdigest(), 16) % len(s)]

    def szene(self, art, titel, laune, saetze, **daten):
        self.szenen.append({"art": art, "titel": titel, "laune": laune, "saetze": [s for s in saetze if s], "daten": daten})


def _von100(p, unten, oben):
    """„An 82 von 100 Tagen war es mehr.“ p = Anteil der Tage darunter. unten/oben: Satz, wenn der Tag am Rand liegt."""
    if p is None:
        return None
    if p < 1:
        return unten
    if p > 99:
        return oben
    if p < 50:
        return f"An {zahl(100 - p)} von 100 Tagen war es mehr."
    return f"An {zahl(p)} von 100 Tagen war es weniger."


def _laune(p):
    """-1 schlecht, 0 mittel, 1 gut (p: 0 schlecht … 100 gut)."""
    return 0 if p is None else 1 if p >= 60 else -1 if p <= 40 else 0


def _uhr(t):
    return f"{datetime.fromtimestamp(t, TZ).hour} Uhr"


def _reihe(tage, k):
    return [None if x[k] is None else round(x[k], 2) for x in tage]


def baue(tage, stunden_mix, preis, last, nachbar):
    """Alle Szenen mit Text und Zahlen. Reine Rechnung ohne Abrufe, damit sie sich testen lässt."""
    x, vorher, d = tage[-1], tage[:-1], tage[-1]["d"]
    T = Text(d.isoformat())
    u = urteil(tage)
    R = {k: rang([y[k] for y in vorher], x[k]) for k in ("wind", "sonne", "ws", "fossil", "co2", "preis")}
    mittel = lambda k: (lambda w: sum(w) / len(w) if len(w) >= MIN_TAGE else None)([y[k] for y in vorher if y[k] is not None])
    m = {k: mittel(k) for k in ("wind", "sonne", "fossil", "co2", "preis", "ws_pct")}

    # 1 Begrüßung mit Urteil
    s = [T.wahl("Hallo, ich bin Volt.", "Guten Tag, hier ist Volt.", "Volt hier, mit dem Tagesbericht."),
         f"Wir schauen auf {TAGE[d.weekday()]}, den {d.day}. {MONATE[d.month - 1]}."]
    if u:
        s.append(f"Für die Energiewende war das ein {u['wort']}er Tag.")
        s.append(f"Von {u['von']} Tagen liegt er auf Platz {u['platz']}. Platz 1 ist der beste." if u["platz"] > 1
                 else f"Es war sogar der beste von {u['von']} Tagen.")
        if "preis" not in u["noten"]:
            s.append("Der Strompreis fehlt in diesem Urteil, dafür habe ich keine Vergleichswerte.")
    else:
        s.append("Für ein Urteil fehlen mir noch Vergleichstage. Ich nenne dir nur die Zahlen.")
    T.szene("start", "Das Urteil", _laune(None if not u else u["stufe"] * 25), s, urteil=u and {k: u[k] for k in ("punkte", "platz", "von", "stufe", "wort")})

    # 2 Wind
    p = R["wind"]
    s = [T.wahl(f"Zuerst der Wind: Er lieferte im Schnitt {gw(x['wind'])} Gigawatt.",
                f"Schauen wir auf den Wind. Im Schnitt kamen {gw(x['wind'])} Gigawatt.")]
    s.append(_von100(p, "So wenig war es ein ganzes Jahr lang fast nie.", "Mehr war es ein ganzes Jahr lang fast nie."))
    if m["wind"]:
        q = x["wind"] / m["wind"]
        s.append(f"Üblich sind {gw(m['wind'])} Gigawatt." + (" Es war also Flaute." if q < .4 else " Da fehlte viel." if q < .7 else
                                                            " Da war ordentlich was los." if q > 1.5 else ""))
    T.szene("wind", "Wind", _laune(p), s, wert=round(x["wind"], 1), mittel=m["wind"] and round(m["wind"], 1), reihe=_reihe(tage, "wind"))

    # 3 Sonne
    p, ps = R["sonne"], saison(tage, "sonne")
    s = [T.wahl(f"Die Sonne schaffte im Schnitt {gw(x['sonne'])} Gigawatt, über Tag und Nacht gerechnet.",
                f"Von der Sonne kamen im Schnitt {gw(x['sonne'])} Gigawatt, Tag und Nacht zusammengerechnet.")]
    s.append(_von100(p, "Kaum ein Tag im Jahr war schwächer.", "Kaum ein Tag im Jahr war stärker."))
    if p is not None and ps is not None:
        mon = MONATE[d.month - 1]
        s.append(f"Für {mon} ist das sogar viel." if p <= 40 and ps >= 65 else f"Für {mon} ist das normal." if p <= 40 and ps > 35 else
                 f"Selbst für {mon} ist das wenig." if p <= 40 else
                 f"Für {mon} ist das aber wenig." if ps < 35 else "")
    T.szene("sonne", "Sonne", _laune(p), s, wert=round(x["sonne"], 1), mittel=m["sonne"] and round(m["sonne"], 1), reihe=_reihe(tage, "sonne"))

    # 4 Kohle und Gas
    p = R["fossil"]
    anteil = 100 * x["fossil"] / x["erz"]
    viel = p is not None and p >= 60
    s = [("Trotzdem liefen viele Kohle- und Gaskraftwerke." if viel and R["ws"] is not None and R["ws"] >= 60 else
          T.wahl("Die Lücke mussten Kohle und Gas füllen.", "Also mussten Kohle und Gas ran.") if viel else
          "Kohle und Gas hatten wenig zu tun." if p is not None and p <= 40 else "Dann zu Kohle und Gas."),
         f"Sie lieferten im Schnitt {gw(x['fossil'])} Gigawatt, das waren {zahl(anteil)} Prozent der Stromerzeugung."]
    s.append(_von100(p, "So wenig war es fast nie in diesem Jahr.", "Mehr war es ein ganzes Jahr lang fast nie."))
    if x["co2"] is not None:
        s.append(f"Je Kilowattstunde entstanden {zahl(x['co2'])} Gramm CO₂" +
                 (f", im Jahresschnitt sind es {zahl(m['co2'])}." if m["co2"] else "."))
    if stunden_mix:
        fos = lambda h: sum(h["mw"].get(k, 0) for k in ("Braunkohle", "Steinkohle", "Gas"))
        top = max(stunden_mix, key=fos)
        s.append(f"Am meisten gebraucht wurden sie um {_uhr(top['t'])}, mit {gw(fos(top) / 1000)} Gigawatt.")
    gruppen = [("Kohle", ("Braunkohle", "Steinkohle")), ("Gas", ("Gas",)), ("Wind", ("Wind",)),
               ("Bio, Wasser", ("Biomasse", "Wasser")), ("Sonne", ("Solar",)), ("Übrige", ("Sonstige", "Pumpspeicher", "Kernkraft"))]
    T.szene("mix", "Kohle und Gas", _laune(None if p is None else 100 - p), s, wert=round(x["fossil"], 1), anteil=round(anteil),
            last=last and round(last, 1), namen=[g[0] for g in gruppen],
            stunden=[[h["t"]] + [round(sum(h["mw"].get(k, 0) for k in ks) / 1000, 2) for _, ks in gruppen] for h in stunden_mix or []])

    # 5 Nachbarn (zählt nicht zum Urteil)
    if nachbar:
        sal, land = nachbar["saldo"], nachbar["land"]
        if abs(sal) < .5:
            s = ["Mit den Nachbarländern war es fast ausgeglichen: Was hereinkam, ging auch wieder hinaus."]
        elif sal > 0:
            s = [f"Aus dem Ausland kamen unterm Strich {gw(sal)} Gigawatt dazu, am meisten aus {AUS.get(land[0][0], energy.EU_NAMES[land[0][0]])}."]
        else:
            s = [f"Unterm Strich gingen {gw(-sal)} Gigawatt ins Ausland, am meisten "
                 f"{NACH.get(land[-1][0], 'nach ' + energy.EU_NAMES[land[-1][0]])}."]
        s.append("Das zählt nicht zum Urteil, denn gekauft wird oft, weil es woanders billiger ist." if sal >= .5 else
                 "Das zählt nicht zum Urteil.")
        T.szene("nachbarn", "Nachbarländer", 0, s, saldo=round(sal, 1), land=[[energy.EU_NAMES[c], round(v, 2)] for c, v in land])

    # 6 Preis
    if preis:
        p = R["preis"]
        s = [f"Und der Preis? An der Börse kostete Strom im Schnitt {zahl(preis['mittel'], 1)} Cent je Kilowattstunde."]
        s.append(None if p is None else "So billig war er ein ganzes Jahr lang fast nie." if p < 1 else
                 "So teuer war er ein ganzes Jahr lang fast nie." if p > 99 else
                 f"An {zahl(100 - p)} von 100 Tagen war er teurer." if p < 50 else f"An {zahl(p)} von 100 Tagen war er billiger.")
        hoch = max(preis["stunden"], key=lambda z: z[1])
        s.append(f"Am teuersten war es um {_uhr(hoch[0])} mit {zahl(hoch[1], 1)} Cent.")
        if preis["negativ"] >= .5:
            n = preis["negativ"]
            s.append(("Rund eine Stunde" if n < 1.5 else f"Rund {zahl(n)} Stunden") + " lang lag der Preis unter null."
                     " Dann gibt es mehr Strom, als gebraucht wird. Billig, aber auch ein Problem.")
        T.szene("preis", "Börsenpreis", _laune(None if p is None else 100 - p), s, wert=round(preis["mittel"], 1),
                mittel=m["preis"] and round(m["preis"], 1), stunden=[[t, round(v, 2)] for t, v in preis["stunden"]])

    # 7 Fazit
    s = []
    if u:
        gut = [w for k, w in (("ws", "viel Strom aus Wind und Sonne"), ("fossil", "wenig Kohle und Gas"), ("preis", "ein niedriger Preis"))
               if u["noten"].get(k, 50) >= 60]
        schlecht = [w for k, w in (("ws", "wenig Strom aus Wind und Sonne"), ("fossil", "viel Kohle und Gas"), ("preis", "ein hoher Preis"))
                    if u["noten"].get(k, 50) <= 40]
        liste = lambda a: " und ".join([", ".join(a[:-1]), a[-1]] if len(a) > 1 else a)
        s.append(f"Mein Fazit: ein {u['wort']}er Tag.")
        s.append(f"Gut war: {liste(gut)}." if gut else None)
        s.append((f"Schlecht war: {liste(schlecht)}." if not gut else f"Nicht gut war: {liste(schlecht)}.") if schlecht else None)
        s.append("Kein Punkt stach heraus." if not gut and not schlecht else None)
    if m["ws_pct"]:
        s.append(f"Wind und Sonne lieferten an diesem Tag {zahl(x['ws_pct'])} Prozent des Stroms, im Schnitt des Jahres sind es {zahl(m['ws_pct'])} Prozent.")
        s.append("Ein einzelner Tag entscheidet nicht, ob die Energiewende klappt. Er zeigt aber, " +
                 ("was passiert, wenn Wind und Sonne fehlen." if R["ws"] is not None and R["ws"] <= 40 else
                  "was geht, wenn das Wetter mitspielt." if R["ws"] is not None and R["ws"] >= 60 else "wie sehr es auf das Wetter ankommt."))
    s.append(T.wahl("Bis morgen!", "Das war's. Bis morgen!", "Danke fürs Zuhören, bis morgen!"))
    T.szene("fazit", "Fazit", _laune(None if not u else u["stufe"] * 25), s, noten=u and u["noten"], jahr=u and u["jahr"],
            wort=u and u["wort"], ws_pct=round(x["ws_pct"]), ws_mittel=m["ws_pct"] and round(m["ws_pct"]))

    fehlt = (["Börsenpreis"] if not preis else ["Preisvergleich mit dem Jahr"] if u and "preis" not in u["noten"] else []) + ([] if nachbar else ["Nachbarländer"]) + ([] if stunden_mix else ["Stundenwerte"])
    return {"tag": d.isoformat(), "version": VERSION, "wort": u and u["wort"], "stufe": u and u["stufe"], "platz": u and u["platz"],
            "von": u and u["von"], "szenen": T.szenen, "fehlt": fehlt, "vergleichstage": len(vorher),
            "werte": {k: x[k] and round(x[k], 1) for k in ("wind", "sonne", "fossil")} | {"preis": preis and round(preis["mittel"], 1)}}


def rechne(tag=None):
    """Zahlen holen und Bericht bauen; None ohne Daten. Einzelne Quellen dürfen fehlen, der Strommix nicht."""
    tage = tageswerte(tag)
    if not tage or (tag and tage[-1]["d"] != tag):
        return None
    d = tage[-1]["d"]

    def hole(fn):
        try:
            return fn(d)
        except Exception as e:
            print("bericht:", fn.__name__, e, flush=True)
            return None
    preis, last, nachbar = hole(preis_tag), hole(last_tag), hole(nachbarn)
    std = hole(lambda t: energy.mix(t.isoformat())["hours"]) or []
    tage[-1]["preis"] = preis and preis["mittel"]           # Berichtstag immer aus denselben Viertelstunden wie die Grafik
    return baue(tage, std if len(std) >= stunden(d) - 1 else [], preis, last, nachbar)


# --------------------------------------------------------------------------- Ton und Ablage
def _datei(tag, endung):
    return os.path.join(DATA, f"{tag}.{endung}")


def lade(tag):
    try:
        with open(_datei(tag, "json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def vorhanden():
    try:
        return sorted(n[:-5] for n in os.listdir(DATA) if re.fullmatch(r"\d{4}-\d\d-\d\d\.json", n))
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


def vertone(b):
    """Ton holen -> (mp3 oder None, Zeiten). Ein Fehler der Stimme verhindert den Bericht nicht."""
    s = saetze(b)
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


def schritt():
    """Neuen Bericht bauen, wenn es einen neuen Tag gibt, die Zahlen nachgebessert wurden oder der Ton noch fehlt."""
    b = rechne()
    if not b:
        return
    alt = lade(b["tag"])
    k = kennung(b)
    if alt and alt["version"] == VERSION and alt["ton"]:
        if alt["kennung"] == k or time.time() - alt["t"] < NACH_BESSERN:
            return
    if not alt or (alt["kennung"] != k and not alt["ton"]):     # sofort stumm zeigen; ein vertonter Bericht bleibt, bis der neue Ton da ist
        _ablegen(b, k, None, stumm(saetze(b)))
    mp3, zeiten = vertone(b)
    if mp3:
        _ablegen(b, k, mp3, zeiten)
        for n in os.listdir(DATA):                  # Ton der vorigen Fassung
            if n.startswith(b["tag"] + "-") and n != f"{b['tag']}-{k}.mp3":
                os.remove(os.path.join(DATA, n))
    for tag in vorhanden()[:-KEEP]:
        for n in os.listdir(DATA):
            if n.startswith(tag):
                os.remove(os.path.join(DATA, n))


def _ablegen(b, k, mp3, zeiten):
    os.makedirs(DATA, exist_ok=True)
    if mp3:                                         # Name mit Kennung: Text und Ton passen immer zusammen
        with open(_datei(f"{b['tag']}-{k}", "mp3"), "wb") as f:
            f.write(mp3)
    _schreibe(_datei(b["tag"], "json"), {**b, **zeiten, "kennung": k, "t": time.time(), "ton": bool(mp3)})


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
    tag = tag or (alle[-1] if alle else None)
    b = lade(tag) if tag in alle else None
    if not b:
        raise HTTPException(404, "Noch kein Bericht vorhanden")
    i = alle.index(tag)
    return {**b, "mp3": f"api/bericht/ton/{tag}-{b['kennung']}.mp3" if b["ton"] else None,
            "zurueck": alle[i - 1] if i else None, "vor": alle[i + 1] if i + 1 < len(alle) else None}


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
