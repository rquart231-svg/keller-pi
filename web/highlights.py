"""Highlights für den Tagesbericht „Volt“ (Nutzerwunsch 25.12.2026): Was stach an dem Tag heraus, gut wie schlecht?

Der Nutzer will ausdrücklich nicht nur seine Beispiele hören, sondern alles, was für oder gegen den Tag spricht, auf Fakten gestützt
und nicht einseitig. Die Regeln decken die üblichen Argumente beider Seiten ab: Flaute und fehlende Speicher, Überschuss und wertloser
Solarstrom, Preise, Importe, Netzeingriffe, aber auch Stunden ohne Kohle und Gas, sauberer Strom und ein stabiles Netz.

Bewusst weggelassen, weil es im Gesamtbild wenig sagt (Prüfung vom 25.12.2026): „teurer gekauft als verkauft“ (ist fast immer so),
kleine Schwankungen der Netzfrequenz als „Beinahe-Blackout“, einzelne Rekordminuten, installierte Leistung und Import als Beweis für Mangel.
Zu Stunden ohne Kohle und Gas gehört deshalb der ganze Tag, zu negativen Preisen der Betrag.

Jede Regel prüft eine Sache und meldet sich nur, wenn sie wirklich auffiel. Ein Highlight hat ein Gewicht (0 bis rund 120:
wie ungewöhnlich), ein Vorzeichen (1 gut, -1 schlecht), höchstens drei kurze Sätze und eine Grafik. waehle() nimmt die
wichtigsten, bis die Sprechzeit voll ist; was an den beiden Tagen davor schon dran war, zählt weniger, und gibt es etwas Auffälliges
für die andere Seite, kommt es mit hinein. Reine Rechnung ohne Abrufe. Fehlen Daten, meldet sich die Regel nicht.

Vereinfachungen, die unter dem Bericht stehen: Mehr Windräder heißt gleiches Wetter und entsprechend mehr Strom. Geldbeträge
sind mit dem Börsenpreis der jeweiligen Viertelstunde oder Stunde gerechnet, nicht das, was Haushalte bezahlen."""
import re
from datetime import datetime, timedelta

import energy
from energy import TZ

MIN_TAGE = 300          # weniger Vergleichstage: kein Vergleich mit dem Jahr
ZEICHEN = 450           # so viel Text dürfen die Highlights zusammen haben (rund 14 Zeichen je Sekunde)
GEGENSEITE = 40         # ab diesem Gewicht kommt mindestens ein Punkt der anderen Seite dazu
WIEDERHOLT = (30, 15)   # Abzug, wenn das Thema gestern oder vorgestern schon dran war
KERNKRAFT_GW = 4        # die drei letzten, am 15.04.2023 abgeschalteten Kernkraftwerke zusammen (web/fakten.py)
SPEICHER_GWH = 40 + 36  # Pumpspeicher und alle Batterien in Deutschland, einmal voll (web/fakten.py)
KOHLE_GAS = ("Braunkohle", "Steinkohle", "Gas")
MEHR_WIND = {2: "doppelt", 4: "viermal", 10: "zehnmal"}     # Gedankenspiel: so viel mal so viele Windräder
AUS = {"ch": "der Schweiz", "nl": "den Niederlanden"}               # Länder mit Artikel
NACH = {"ch": "in die Schweiz", "nl": "in die Niederlande"}
ZAHLWORT = ["null", "eine", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf"]
GRUPPEN = [("Kohle", ("Braunkohle", "Steinkohle")), ("Gas", ("Gas",)), ("Wind", ("Wind",)),
           ("Bio, Wasser", ("Biomasse", "Wasser")), ("Sonne", ("Solar",)), ("Übrige", ("Sonstige", "Pumpspeicher", "Kernkraft"))]


# --------------------------------------------------------------------------- Schreibweise
def zahl(v, d=0):
    """Deutsche Schreibweise, ohne „-0“."""
    s = f"{v:,.{d}f}".replace(",", "x").replace(".", ",").replace("x", ".")
    return s[1:] if s.startswith("-") and not re.search("[1-9]", s) else s


def gw(v):
    return zahl(v, 0 if abs(v) >= 9.95 else 1)


def cent(v):
    """Preis zum Vorlesen, unter null mit „minus“."""
    s = zahl(v, 1)
    return "minus " + s[1:] if s[0] == "-" else s


def uhr(t):
    return f"{datetime.fromtimestamp(t, TZ).hour} Uhr"


def anzahl(n, ein, mehr):
    """3 -> „drei Stunden“ (mindestens 1)."""
    n = max(1, round(n))
    return f"{ZAHLWORT[n] if n <= 12 else n} {ein if n == 1 else mehr}"


def millionen(euro):
    """Gerundet, unter einer halben Million gar nicht."""
    m = euro / 1e6
    if m < .5:
        return None
    n = round(m) if m < 20 else round(m / 5) * 5 if m < 100 else round(m / 10) * 10
    return "rund eine Million Euro" if n == 1 else f"rund {zahl(n)} Millionen Euro"


def gross(s):
    return s[0].upper() + s[1:]


# --------------------------------------------------------------------------- Vergleich
def rang(werte, v, mindestens=MIN_TAGE):
    """Von 100 Vergleichstagen lagen so viele unter v. None bei zu wenigen Tagen."""
    werte = [x for x in werte if x is not None]
    if v is None or len(werte) < mindestens:
        return None
    return 100 * sum(x < v for x in werte) / len(werte)


def seit(tage, k, richtung):
    """„So viel gab es zuletzt vor sechs Wochen.“ None, wenn es vor weniger als vier Wochen schon einmal so war."""
    v, d = tage[-1][k], tage[-1]["d"]
    wort = "viel" if richtung > 0 else "wenig"
    frueher = [(d - x["d"]).days for x in tage[:-1] if x[k] is not None and (x[k] >= v if richtung > 0 else x[k] <= v)]
    if not frueher:
        return f"So {wort} gab es ein ganzes Jahr lang nicht." if len(tage) > MIN_TAGE else None
    n = min(frueher)
    if n < 28:
        return None
    return f"So {wort} gab es zuletzt vor {anzahl(n / 7, 'Woche', 'Wochen') if n < 84 else anzahl(n / 30.4, 'Monat', 'Monaten')}."


def erneuerbar(mw):
    """Wind, sonstige Erneuerbare (Sonne, Biomasse, Wasser) in GW aus einer Stunde des Strommixes."""
    return mw.get("Wind", 0) / 1000, sum(mw.get(k, 0) for k in ("Solar", "Biomasse", "Wasser")) / 1000


def mehr_wind(stunden_mix, last):
    """Hätte mehr Wind gereicht? Je Faktor: Ø Erneuerbare in GW und Zahl der Stunden, in denen sie unter dem Verbrauch lagen, und
    wie viel Prozent des Verbrauchs sie deckten (Überschuss einer Stunde hilft einer anderen nicht).
    None, wenn nicht jede Stunde Strommix und Verbrauch hat."""
    if not stunden_mix or not last or any(h["t"] not in last["stunden"] for h in stunden_mix):
        return None
    out = {}
    for k in (1, *MEHR_WIND):
        r = [(k * w + s, last["stunden"][h["t"]]) for h in stunden_mix for w, s in [erneuerbar(h["mw"])]]
        out[k] = {"gw": sum(a for a, _ in r) / len(r), "fehlt_h": sum(a < b for a, b in r), "last": sum(b for _, b in r) / len(r),
                  "deckt": 100 * sum(min(a, b) for a, b in r) / sum(b for _, b in r)}
    return out


# --------------------------------------------------------------------------- Regeln
def _hl(art, titel, gewicht, richtung, saetze, thema=None, gruppe=None, **daten):
    """thema: für die Wiederholung an Folgetagen. gruppe: Aus einer Gruppe kommt höchstens ein Highlight in den Bericht."""
    return {"thema": thema or art, "gruppe": gruppe or thema or art, "art": art, "titel": titel, "gewicht": gewicht, "richtung": richtung, "saetze": [s for s in saetze if s], "daten": daten}


def _reihe(tage, k):
    return [None if x[k] is None else round(x[k], 2) for x in tage]


def serie(tage, schwach):
    """Wie viele Tage in Folge (mit dem Berichtstag) Wind und Sonne zusammen unter der Hälfte bzw. über dem Anderthalbfachen des
    Jahresmittels lagen. Fehlt ein Tag, endet die Reihe dort."""
    m = sum(x["ws"] for x in tage) / len(tage)
    n = 0
    for x in reversed(tage):
        if x["d"] != tage[-1]["d"] - timedelta(days=n) or not (x["ws"] < .5 * m if schwach else x["ws"] > 1.5 * m):
            break
        n += 1
    return n


def rest(stunden_mix, last):
    """Je Stunde: (Zeit, Lücke in GW nach Wind, Sonne, Biomasse und Wasser, Verbrauch, Wind, Sonne)."""
    out = []
    for h in stunden_mix:
        w, s = erneuerbar(h["mw"])
        v = last["stunden"][h["t"]]
        out.append((h["t"], v - w - s, v, w, h["mw"].get("Solar", 0) / 1000))
    return out


def eigene(tage, stunden_mix, preis, last, nachbar, hz, mw, euwind):
    """Weitere Auffälligkeiten aus den Stundenwerten."""
    out, x, vorher = [], tage[-1], tage[:-1]
    # Mehrere Tage in Folge
    if len(vorher) >= MIN_TAGE:
        for schwach in (True, False):
            n = serie(tage, schwach)
            if n >= 3:
                out.append(_hl("tage", "Dunkelflaute" if schwach else "Starke Tage", 50 + 8 * min(n, 7), -1 if schwach else 1, [
                    f"Schon {anzahl(n, 'Tag', 'Tage')} in Folge liefern Wind und Sonne {'weniger als halb so viel wie üblich' if schwach else 'deutlich mehr als üblich'}."],
                    thema="serie", werte=[[y["d"].isoformat(), round(y["ws"], 1)] for y in tage[-21:]], mittel=round(sum(y["ws"] for y in vorher) / len(vorher), 1), n=n))
    if mw:
        R = rest(stunden_mix, last)
        # Die schwächste Stunde: Wer hat dann geliefert? Unter 10 Prozent ist normal (jede 14. Stunde, viele windarme Nächte)
        t, _, v, w, s = min(R, key=lambda z: (z[3] + z[4]) / z[2])
        teil = 100 * (w + s) / v
        if teil < 7:
            f = next(sum(h["mw"].get(k, 0) for k in KOHLE_GAS) for h in stunden_mix if h["t"] == t) / 1000
            imp = nachbar and (nachbar.get("stunden") or {}).get(t)
            out.append(_hl("vergleich", "Schwächste Stunde", 50 + 6 * (7 - teil), -1, [
                f"Um {uhr(t)} deckten Wind und Sonne {'nicht einmal ein' if teil < 1 else 'nur ein' if teil < 1.5 else 'nur ' + zahl(teil)} Prozent des Verbrauchs.",
                f"Von {gw(v)} Gigawatt kamen {gw(f)} aus Kohle und Gas" + (f" und {gw(imp)} aus dem Ausland." if imp and imp >= 3 else ".")], thema="stunde", gruppe="kohlegas",
                balken=[["Verbrauch", round(v, 1), "d"], ["Kohle und Gas", round(f, 1), "b"], ["Wind und Sonne", round(w + s, 1), "a"]],
                einheit="GW", kopf=f"Deutschland um {uhr(t)}"))
        # Was Speicher hätten leisten müssen
        luecke = sum(max(0, z[1]) for z in R)
        p = rang([y["fossil"] for y in vorher], x["fossil"])
        if luecke > 5 * SPEICHER_GWH and p is not None and p >= 80:
            out.append(_hl("vergleich", "Speicherlücke", 60, -1, [
                "Wind, Sonne, Biomasse und Wasser reichten bei Weitem nicht.",
                f"Um den Rest aus Speichern zu holen, bräuchte Deutschland {zahl(luecke / SPEICHER_GWH)}-mal so viele Batterien und Pumpspeicher wie heute."],
                thema="speicher", gruppe="ersatz", einheit="GWh", kopf="Strommenge an diesem Tag",
                balken=[["Lücke nach Wind, Sonne, Biomasse und Wasser", round(luecke), "b"], ["Alle Batterien und Pumpspeicher, einmal voll", SPEICHER_GWH, "a"]]))
        # Schnelles Hochfahren
        drei = [i for i in range(len(R) - 3) if R[i + 3][0] - R[i][0] == 3 * 3600]        # nur ohne Lücke dazwischen
        if drei:
            i = max(drei, key=lambda k: R[k + 3][1] - R[k][1])
            a, b = R[i], R[i + 3]
            if b[1] - a[1] >= 30:            # im Sommer 2026 an rund jedem fünften Tag
                grund = ", weil die Sonne nachließ" if a[4] - b[4] > .5 * (b[1] - a[1]) else ""
                out.append(_hl("vergleich", "Schneller Wechsel", min(100, 50 + 4 * (b[1] - a[1] - 30)), -1, [
                    f"Ab {uhr(a[0])} mussten Kraftwerke, Speicher und Importe in drei Stunden {gw(b[1] - a[1])} Gigawatt zusätzlich liefern{grund}."],
                    thema="rampe", einheit="GW", kopf="Bedarf nach Wind, Sonne, Biomasse und Wasser",
                    balken=[[f"Um {uhr(a[0])}", round(a[1], 1), "a"], [f"Um {uhr(b[0])}", round(b[1], 1), "b"]]))
    # Flaute nur hier oder auch nebenan?
    w = [y["wind"] for y in vorher]
    if euwind and len(euwind) >= 4 and len(w) >= MIN_TAGE and x["wind"] < .5 * sum(w) / len(w):
        n, genug, von = sum(p < 50 for _, p in euwind), sum(p >= 80 for _, p in euwind), len(euwind)
        if 2 * n >= von or 4 * genug >= 3 * von:
            weit = 2 * n >= von
            out.append(_hl("vergleich", "Flaute auch nebenan" if weit else "Wind gab es nebenan", 45 + 25 * n / von if weit else 50, -1 if weit else 0, [
                f"Die Flaute reichte über Deutschland hinaus: In {'allen' if n == von else f'{ZAHLWORT[n]} von'} {ZAHLWORT[von]} geprüften Ländern ringsum gab es nicht einmal halb so viel Windstrom wie üblich." if weit else
                f"Die Flaute traf vor allem Deutschland: In {f'allen {ZAHLWORT[von]}' if genug == von else f'{ZAHLWORT[genug]} von {ZAHLWORT[von]}'} geprüften Ländern ringsum gab es ungefähr so viel Windstrom wie üblich oder mehr."],
                thema="europa", einheit="%", kopf="Windstrom, üblich sind 100 %",
                balken=[["Deutschland", round(100 * x["wind"] / (sum(w) / len(w))), "a"]] + [[c, round(p), "b" if p < 50 else "d"] for c, p in euwind]))
    # Kernkraft-Vergleich
    p = rang([y["fossil"] for y in vorher], x["fossil"])
    if p is not None and p >= 70:
        out.append(_hl("vergleich", "Und die Kernkraft?", 56, -1 if KERNKRAFT_GW >= .1 * x["fossil"] else 0, [
            f"Die drei 2023 abgeschalteten Kernkraftwerke hätten rund {zahl(min(100, 100 * KERNKRAFT_GW / x['fossil']))} Prozent davon ersetzen können, was Kohle und Gas lieferten."],
            thema="kernkraft", gruppe="ersatz", einheit="GW", kopf="Leistung im Schnitt",
            balken=[["Kohle und Gas", round(x["fossil"], 1), "b"], ["Die drei letzten Kernkraftwerke", KERNKRAFT_GW, "a"]]))
    # Was Solarstrom wert war
    p = rang([y["sonne"] for y in vorher], x["sonne"])
    if preis and stunden_mix and p is not None and p >= 50:
        je = dict(preis["stunden"])
        paare = [(h["mw"].get("Solar", 0), je[h["t"]]) for h in stunden_mix if h["t"] in je]
        menge = sum(s for s, _ in paare)
        if menge and len(paare) == len(stunden_mix):
            wert = sum(s * v for s, v in paare) / menge
            if preis["mittel"] - wert >= 3 and wert < .5 * preis["mittel"]:
                out.append(_hl("vergleich", "Solarstrom wenig wert", 66 if wert > 1 else 82, -1, [
                    "Solarstrom war an der Börse nichts mehr wert, er kostete sogar Geld." if wert < 0 else
                    "Solarstrom war an der Börse fast nichts wert, weil alle Anlagen gleichzeitig liefern." if wert < .1 else
                    f"Solarstrom brachte an der Börse nur {zahl(wert, 1)} Cent, weil alle Anlagen gleichzeitig liefern."],
                    thema="solarwert", gruppe="ueberschuss", einheit="ct/kWh", kopf="Börsenpreis im Schnitt",
                    balken=[["Ganzer Tag", round(preis["mittel"], 1), "d"], ["Wenn die Sonne schien", round(wert, 1), "a"]]))
    # Große Preisspanne
    if preis:
        tief, hoch = min(preis["stunden"], key=lambda z: z[1]), max(preis["stunden"], key=lambda z: z[1])
        if hoch[1] - tief[1] >= 25:          # 2025/26 an rund 6 von 100 Tagen
            out.append(_hl("preis", "Preis fuhr Achterbahn", min(95, 60 + 1.5 * (hoch[1] - tief[1] - 25)), 0, [
                f"Der Strompreis fuhr Achterbahn: {cent(tief[1])} Cent um {uhr(tief[0])}, {cent(hoch[1])} Cent um {uhr(hoch[0])}.",
                "Mit mehr Speichern wäre der Unterschied kleiner."], thema="spanne", gruppe="teuer",
                wert=round(preis["mittel"], 1), mittel=None, stunden=[[t, round(v, 2)] for t, v in preis["stunden"]]))
    # Treibhausgase
    c = [y["co2"] for y in vorher if y["co2"] is not None]
    p = rang(c, x["co2"])
    if p is not None and (p <= 15 or p >= 85):
        m = sum(c) / len(c)
        out.append(_hl("vergleich", "Sauberer Strom" if p <= 15 else "Schmutziger Strom", 1.3 * abs(p - 50), 1 if p <= 15 else -1, [
            f"Der Strom war {'so sauber wie selten' if p <= 7 else 'sauberer als sonst' if p <= 15 else 'klimaschädlicher als sonst'}: {zahl(x['co2'])} Gramm CO₂ je Kilowattstunde, üblich sind {zahl(m)}."],
            thema="co2", einheit="Gramm", kopf="CO₂ je Kilowattstunde", balken=[["Üblich", round(m), "d"], ["Dieser Tag", round(x["co2"]), "a" if p <= 15 else "b"]]))
    # Stabiles Netz
    if hz:
        a = max(50 - hz["min"][1], hz["max"][1] - 50)
        if a < .06:
            t, v = hz["min"] if 50 - hz["min"][1] == a else hz["max"]
            out.append(_hl("frequenz", "Stabiles Netz", 42, 1, [f"Das Netz lief stabil: Die Frequenz wich über Minuten gemittelt höchstens rund {zahl(max(a, .01), 2)} Hertz ab."],
                           thema="stabil", stunden=hz["verlauf"], wert=round(v, 2), t=t, gut=True))
    return out


WO = {"Osten": "im Osten", "Ostsee": "auf der Ostsee", "Nordsee": "auf der Nordsee", "Nord–Bayern": "im Netzgebiet von der Nordsee bis Bayern",
      "Westen": "im Westen", "Südwesten": "in Baden-Württemberg"}


def regional(r):
    """Wind im Osten (Netzgebiet mit Brandenburg, dort wohnt der Nutzer) gegen die anderen Gebiete, nur wenn es heraussticht. Immer in Prozent
    dessen, was dort übers Jahr üblich ist. Ganz Deutschland bleibt die Hauptsache, deshalb höchstens ein Highlight."""
    je = dict(r["land"])
    o = je["Osten"]
    andere = {k: v for k, v in je.items() if k != "Osten"}
    best, tief = max(andere, key=andere.get), min(andere, key=andere.get)
    balken = [[k, round(v), "a" if k == "Osten" else "d"] for k, v in r["land"]]
    daten = {"thema": "region", "einheit": "%", "kopf": "Windstrom je Region, üblich sind 100 %", "balken": balken}
    f = r["faktor"]
    mal = f and f >= 3 and (f"Um sich selbst zu versorgen, hätte der Osten mindestens {zahl(int(f) if f < 20 else 5 * int(f / 5))}-mal so viele Windräder gebraucht." if f <= 100
                            else "Dort hätten nicht einmal hundertmal so viele Windräder gereicht.")
    if o < 50 and andere[best] >= 100:
        return [_hl("vergleich", "Flaute bei dir im Osten", min(85, 60 + (andere[best] - o) / 8), -1, [
            f"Bei dir im Osten mit Brandenburg gab es nur {zahl(o)} Prozent des üblichen Windstroms, {WO[best]} dagegen {zahl(andere[best])}.", mal], **daten)]
    if o >= 130 and andere[tief] <= 65:
        return [_hl("vergleich", "Viel Wind bei dir im Osten", min(80, 55 + (o - andere[tief]) / 8), 1, [
            f"Bei dir im Osten mit Brandenburg lief es besonders gut: {zahl(o)} Prozent des üblichen Windstroms, {WO[tief]} nur {zahl(andere[tief])}."], **daten)]
    if o < 25 and f and f >= 10:
        return [_hl("vergleich", "Kaum Wind bei dir im Osten", 62, -1, [
            f"Bei dir im Osten mit Brandenburg gab es nur {zahl(o)} Prozent des üblichen Windstroms.", mal], **daten)]
    return []


def alle(tage, stunden_mix, preis, last, nachbar, netz, hz, euwind=None, region=None):
    """Alle Highlights des Tages und, falls zu wenig auffiel, die Grundwerte (gewicht unter 0)."""
    x, vorher, d = tage[-1], tage[:-1], tage[-1]["d"]
    out = []
    R = {k: rang([y[k] for y in vorher], x[k]) for k in ("wind", "sonne", "fossil", "preis")}

    def mittel(k):
        w = [y[k] for y in vorher if y[k] is not None]
        return sum(w) / len(w) if len(w) >= MIN_TAGE else None
    m = {k: mittel(k) for k in ("wind", "sonne", "fossil", "preis")}
    mix_daten = {"wert": round(x["fossil"], 1), "anteil": round(100 * x["fossil"] / x["erz"]), "last": last and round(last["mittel"], 1),
                 "namen": [g[0] for g in GRUPPEN],
                 "stunden": [[h["t"]] + [round(sum(h["mw"].get(k, 0) for k in ks) / 1000, 2) for _, ks in GRUPPEN] for h in stunden_mix or []]}
    mw = mehr_wind(stunden_mix, last)

    # Wind
    verteilt = lambda k: {"wert": round(x[k], 1), "mittel": m[k] and round(m[k], 1), "reihe": _reihe(tage, k)}
    p = R["wind"]
    if p is not None and p <= 30:
        s = [f"{'Flaute' if x['wind'] < .4 * m['wind'] else 'Wenig Wind'}: Der Wind brachte im Schnitt nur {gw(x['wind'])} Gigawatt, üblich sind {gw(m['wind'])}."]
        satz = None
        if mw:
            k = max((k for k in MEHR_WIND if mw[k]["gw"] < mw[k]["last"]), default=None)      # auch über den ganzen Tag zu wenig
            n = max(k for k in MEHR_WIND)
            if mw[n]["fehlt_h"] >= 3 and k != n:
                satz = f"Selbst zehnmal so viele Windräder hätten {anzahl(mw[n]['fehlt_h'], 'Stunde', 'Stunden')} lang nicht gereicht."
            elif k:
                satz = f"Selbst {MEHR_WIND[k]} so viele Windräder hätten nicht gereicht."
            elif mw[2]["fehlt_h"]:
                satz = f"Selbst mit doppelt so vielen Windrädern hätte {anzahl(mw[2]['fehlt_h'], 'Stunde', 'Stunden')} lang Strom gefehlt."
            if satz and (mw[4]["gw"] < mw[4]["last"] or mw[4]["fehlt_h"] >= 3):
                satz += " An Land ist nur Platz für gut doppelt so viele vorgesehen."
        if satz:
            out.append(_hl("mehrwind", "Flaute" if x["wind"] < .4 * m["wind"] else "Wenig Wind", 2 * (50 - p) + 15, -1, s + [satz], wert=round(x["wind"], 1),
                           last=round(mw[1]["last"], 1), balken=[[k, round(v["gw"], 1), v["fehlt_h"]] for k, v in mw.items()]))
        else:
            out.append(_hl("wind", "Wenig Wind", 2 * (50 - p), -1, s + [seit(tage, "wind", -1)], **verteilt("wind")))
    elif p is not None and p >= 70:
        out.append(_hl("wind", "Viel Wind", 2 * (p - 50), 1, [f"Viel Wind: Im Schnitt kamen {gw(x['wind'])} Gigawatt, üblich sind {gw(m['wind'])}.",
                                                            seit(tage, "wind", 1)], **verteilt("wind")))
    # Sonne: im Winter ist wenig Sonne normal, deshalb zählt nur viel
    p = R["sonne"]
    if p is not None and p >= 80:
        out.append(_hl("sonne", "Viel Sonne", 1.6 * (p - 50), 1, [f"Viel Sonne: Im Schnitt kamen {gw(x['sonne'])} Gigawatt, Tag und Nacht gerechnet.",
                                                               seit(tage, "sonne", 1)], **verteilt("sonne")))
    # Stunden, in denen die Erneuerbaren allein gereicht hätten
    if mw and len(stunden_mix) - mw[1]["fehlt_h"] >= 1:
        mitternacht = lambda t: datetime(t.year, t.month, t.day, tzinfo=TZ).timestamp()
        lang = round((mitternacht(d + timedelta(days=1)) - mitternacht(d)) / 3600)        # 23 bis 25 Stunden
        n = len(stunden_mix) - mw[1]["fehlt_h"]
        out.append(_hl("mix", "Ohne Kohle und Gas", 50 + 2.5 * n, 1, [
            "Rund um die Uhr hätten Wind, Sonne, Biomasse und Wasser allein den Verbrauch gedeckt." if n == lang else
            f"{gross(anzahl(n, 'Stunde', 'Stunden'))} lang hätten Wind, Sonne, Biomasse und Wasser allein den Verbrauch gedeckt, über den ganzen Tag zu {zahl(mw[1]['deckt'])} Prozent."], thema="ohne", **mix_daten))
    # Kohle und Gas
    p, anteil = R["fossil"], zahl(100 * x["fossil"] / x["erz"])
    if p is not None and p >= 70:
        out.append(_hl("mix", "Viel Kohle und Gas", 1.8 * (p - 50), -1, [
            f"Viele Kohle- und Gaskraftwerke mussten laufen, sie lieferten {anteil} Prozent des Stroms."], gruppe="kohlegas", **mix_daten))
    elif p is not None and p <= 30:
        out.append(_hl("mix", "Wenig Kohle und Gas", 1.8 * (50 - p), 1, [
            f"Kohle und Gas lieferten nur {gw(x['fossil'])} Gigawatt, üblich sind {gw(m['fossil'])}."], **mix_daten))
    # Preis
    if preis:
        p, hoch = R["preis"], max(preis["stunden"], key=lambda z: z[1])
        daten = {"wert": round(preis["mittel"], 1), "mittel": m["preis"] and round(m["preis"], 1), "stunden": [[t, round(v, 2)] for t, v in preis["stunden"]]}
        if p is not None and p >= 80:
            mehr = None
            if last and all(t in last["stunden"] for t, _ in preis["stunden"]):      # GW für eine Stunde mal ct/kWh = 10.000 €
                mehr = millionen(sum(last["stunden"][t] * (v - m["preis"]) for t, v in preis["stunden"]) * 1e4)
            out.append(_hl("preis", "Teurer Strom", 2 * (p - 50) + (20 if hoch[1] >= 30 else 0), -1, [
                f"Strom war teuer: an der Börse im Schnitt {zahl(preis['mittel'], 1)} Cent, um {uhr(hoch[0])} sogar {zahl(hoch[1], 1)}.",
                mehr and f"Für ganz Deutschland macht das {mehr} mehr als üblich."], thema="teuer", **daten))
        elif p is not None and p <= 20:
            out.append(_hl("preis", "Billiger Strom", 1.8 * (50 - p), 1, [
                f"Strom war billig: an der Börse im Schnitt {cent(preis['mittel'])} Cent, üblich sind {zahl(m['preis'], 1)}."], thema="billig", **daten))
        if preis["negativ"] >= .75:
            minus = {t for t, v in preis["stunden"] if v < 0}
            f = [sum(h["mw"].get(k, 0) for k in ("Braunkohle", "Steinkohle", "Gas")) / 1000 for h in stunden_mix or [] if h["t"] in minus]
            noch = sum(f) / len(f) if f else None
            geld = nachbar and nachbar.get("draufgezahlt") and millionen(nachbar["draufgezahlt"])
            out.append(_hl("preis", "Zu viel Strom", min(110, 50 + 6 * preis["negativ"]), -1, [
                f"{gross(anzahl(preis['negativ'], 'Stunde', 'Stunden'))} lang gab es zu viel Strom: Der Preis fiel unter null, wer Strom abnahm, bekam Geld dazu.",
                f"Allein beim Strom fürs Ausland waren das {geld}." if geld else
                f"Trotzdem lieferten Kohle und Gas noch {gw(noch)} Gigawatt." if noch and noch >= 3 else None], thema="negativ", gruppe="ueberschuss", **daten))
    # Ausland
    if nachbar and last:
        sal, land = nachbar["saldo"], nachbar["land"]
        daten = {"saldo": round(sal, 1), "land": [[energy.EU_NAMES[c], round(v, 2)] for c, v in land]}
        teil = 100 * sal / last["mittel"]
        wert = nachbar.get("importwert")                                 # + = bezahlt, - = eingenommen, unterm Strich
        minus, plus = wert and millionen(wert), wert and millionen(-wert)
        if teil >= 4:
            out.append(_hl("nachbarn", "Viel Import" if teil >= 10 else "Mehr Import als Export", min(110, 50 + 2.5 * teil), -1, [
                f"{zahl(teil)} Prozent des Stroms kamen netto aus dem Ausland, am meisten aus {AUS.get(land[0][0], energy.EU_NAMES[land[0][0]])}.",
                f"Das kostete an der Börse {minus}, Verkäufe schon abgezogen." if minus else f"Trotzdem blieb ein Plus von {plus}, verkauft wurde zu besseren Preisen." if plus else None],
                gruppe="ausland", **daten))
        elif teil <= -6:
            out.append(_hl("nachbarn", "Viel Export" if teil <= -12 else "Mehr Export als Import", min(95, 45 - 2.5 * teil), -1 if minus else 1 if plus else 0, [
                f"Deutschland hat mehr Strom verkauft als gekauft: im Schnitt {gw(-sal)} Gigawatt, am meisten {NACH.get(land[-1][0], 'nach ' + energy.EU_NAMES[land[-1][0]])}.",
                f"Das brachte an der Börse {plus}, Einkäufe schon abgezogen." if plus else f"Trotzdem blieb unterm Strich ein Minus von {minus}." if minus
                else "An der Börse brachte das unterm Strich fast nichts." if wert is not None else None],
                thema="export", gruppe="ausland", **daten))
    out += eigene(tage, stunden_mix, preis, last, nachbar, hz, mw, euwind)
    if region:
        out += regional(region)
    # Eingriffe ins Netz (Redispatch)
    if netz:
        p = rang(netz["reihe"][:-1], netz["runter"], 60)
        if p is not None and p >= 90 and netz["runter"] >= 1:
            oeko = netz["oeko"] >= .5 * netz["runter"]
            out.append(_hl("netz", "Netz überlastet", 70 + 4 * (p - 90), -1, [
                f"Die Leitungen waren überlastet: Im Schnitt mussten {gw(netz['runter'])} Gigawatt gedrosselt werden, {'vor allem Ökostrom' if oeko else 'vor allem Kraftwerke'}.",
                "So viele Eingriffe gab es ein ganzes Jahr lang nicht." if p == 100 and len(netz["reihe"]) > MIN_TAGE else
                f"So viele Eingriffe gibt es nur an {'einem' if p > 98.5 else zahl(100 - p)} von 100 Tagen."],
                wert=round(netz["runter"], 1), mittel=round(sum(netz["reihe"][:-1]) / len(netz["reihe"][:-1]), 1), reihe=[round(v, 2) for v in netz["reihe"]]))
    # Netzfrequenz
    if hz:
        tief, hoch = 50 - hz["min"][1], hz["max"][1] - 50
        a = max(tief, hoch)
        if a >= .1:
            t, v = hz["min"] if tief >= hoch else hz["max"]
            out.append(_hl("frequenz", "Netzfrequenz", 55 if a < .15 else 85 if a < .2 else 120, -1, [
                f"Das Netz kam aus dem Takt: Um {uhr(t)} {'fiel' if tief >= hoch else 'stieg'} die Frequenz auf {zahl(v, 2)} Hertz, normal sind 50.",
                "Das ist selten, aber weit weg von einem Stromausfall." if a < .2 else "Das ist ein Alarmzeichen für das ganze europäische Netz."],
                stunden=hz["verlauf"], wert=round(v, 2), t=t))
    if len(out) < 2:
        da = {h["art"] for h in out}
        if "wind" not in da and "mehrwind" not in da:
            out.append(_hl("wind", "Wind", -1, 0, [f"Der Wind brachte im Schnitt {gw(x['wind'])} Gigawatt" + (f", üblich sind {gw(m['wind'])}." if m["wind"] else ".")], **verteilt("wind")))
        if "mix" not in da:
            out.append(_hl("mix", "Kohle und Gas", -2, 0, [f"Kohle und Gas lieferten {anteil} Prozent des Stroms."], **mix_daten))
    return out


def waehle(hl, gut, zuletzt=()):
    """Die wichtigsten Highlights in Sprechreihenfolge: erst, was zum Urteil passt, dann die andere Seite.
    gut: Urteil des Tages (True gut, False schlecht, None mittel oder unbekannt: dann nach Gewicht).
    zuletzt: Themen von gestern und vorgestern, sie zählen weniger, solange es genug anderes gibt."""
    def wert(h):
        return h["gewicht"] - (sum(ab for ab, t in zip(WIEDERHOLT, zuletzt) if h["thema"] in t) if h["gewicht"] > 0 else 0)
    hl = sorted(hl, key=lambda h: -wert(h))
    laenge = lambda h: sum(len(s) for s in h["saetze"])
    nimm = []
    for h in hl:
        if any(h["gruppe"] == n["gruppe"] for n in nimm):
            continue
        if len(nimm) >= 2 and (sum(map(laenge, nimm)) + laenge(h) > ZEICHEN or len(nimm) >= 4 or h["gewicht"] < 0):
            continue
        nimm.append(h)
    seiten = {h["richtung"] for h in nimm} - {0}
    if len(seiten) == 1:                                             # nicht einseitig: die stärkste Gegenseite dazu, notfalls statt des schwächsten Punkts
        gegen = next((h for h in hl if h["richtung"] == -min(seiten) and wert(h) >= GEGENSEITE), None)
        if gegen:
            while len(nimm) > 1 and (len(nimm) >= 4 or sum(map(laenge, nimm)) + laenge(gegen) > ZEICHEN):
                nimm.pop()
            nimm.append(gegen)
    if gut is None:
        return nimm
    passt = [h for h in nimm if h["richtung"] != (-1 if gut else 1)]
    andere = [h for h in nimm if h not in passt]
    if passt and andere:
        andere[0]["saetze"] = [("Es gab auch etwas Gutes." if not gut else "Aber es gab auch ein Problem." if len(andere) == 1 else "Aber es gab auch Probleme."), *andere[0]["saetze"]]
    return passt + andere
