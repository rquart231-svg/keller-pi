"""Highlights für den Tagesbericht „Volt“ (Nutzerwunsch 25.12.2026): Was stach an dem Tag heraus, gut wie schlecht?

Jede Regel prüft eine Sache und meldet sich nur, wenn sie wirklich auffiel. Ein Highlight hat ein Gewicht (0 bis rund 120:
wie ungewöhnlich), ein Vorzeichen (1 gut, -1 schlecht), höchstens drei kurze Sätze und eine Grafik. waehle() nimmt die
wichtigsten, bis die Sprechzeit voll ist. Reine Rechnung ohne Abrufe. Fehlen Daten, meldet sich die Regel nicht.

Vereinfachungen, die unter dem Bericht stehen: Mehr Windräder heißt gleiches Wetter und entsprechend mehr Strom. Geldbeträge
sind mit dem Börsenpreis der jeweiligen Viertelstunde oder Stunde gerechnet, nicht das, was Haushalte bezahlen."""
import re
from datetime import datetime

import energy
from energy import TZ

MIN_TAGE = 300          # weniger Vergleichstage: kein Vergleich mit dem Jahr
ZEICHEN = 420           # so viel Text dürfen die Highlights zusammen haben (rund 14 Zeichen je Sekunde)
MEHR_WIND = (2, 4)      # Gedankenspiel: doppelt und viermal so viele Windräder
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
    """Hätte mehr Wind gereicht? Je Faktor: Ø Erneuerbare in GW und Zahl der Stunden, in denen sie unter dem Verbrauch lagen.
    None, wenn nicht jede Stunde Strommix und Verbrauch hat."""
    if not stunden_mix or not last or any(h["t"] not in last["stunden"] for h in stunden_mix):
        return None
    out = {}
    for k in (1, *MEHR_WIND):
        r = [(k * w + s, last["stunden"][h["t"]]) for h in stunden_mix for w, s in [erneuerbar(h["mw"])]]
        out[k] = {"gw": sum(a for a, _ in r) / len(r), "fehlt_h": sum(a < b for a, b in r), "last": sum(b for _, b in r) / len(r)}
    return out


# --------------------------------------------------------------------------- Regeln
def _hl(art, titel, gewicht, richtung, saetze, **daten):
    return {"art": art, "titel": titel, "gewicht": gewicht, "richtung": richtung, "saetze": [s for s in saetze if s], "daten": daten}


def _reihe(tage, k):
    return [None if x[k] is None else round(x[k], 2) for x in tage]


def alle(tage, stunden_mix, preis, last, nachbar, netz, hz):
    """Alle Highlights des Tages und, falls zu wenig auffiel, die Grundwerte (gewicht unter 0)."""
    x, vorher, d = tage[-1], tage[:-1], tage[-1]["d"]
    out = []
    R = {k: rang([y[k] for y in vorher], x[k]) for k in ("wind", "sonne", "ws", "fossil", "preis")}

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
            a, b = MEHR_WIND
            if mw[b]["gw"] < mw[b]["last"]:
                satz = "Selbst viermal so viele Windräder hätten nicht gereicht."
            elif mw[a]["gw"] < mw[a]["last"]:
                satz = "Selbst doppelt so viele Windräder hätten nicht gereicht."
            elif mw[a]["fehlt_h"]:
                satz = f"Selbst mit doppelt so vielen Windrädern hätte {anzahl(mw[a]['fehlt_h'], 'Stunde', 'Stunden')} lang Strom gefehlt."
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
        n = len(stunden_mix) - mw[1]["fehlt_h"]
        out.append(_hl("mix", "Ohne Kohle und Gas", 60 + 2 * n, 1, [
            "Rund um die Uhr hätten Wind, Sonne, Biomasse und Wasser allein den Verbrauch gedeckt." if n == len(stunden_mix) else
            f"{gross(anzahl(n, 'Stunde', 'Stunden'))} lang hätten Wind, Sonne, Biomasse und Wasser allein den ganzen Verbrauch gedeckt."], **mix_daten))
    # Kohle und Gas
    p, anteil = R["fossil"], zahl(100 * x["fossil"] / x["erz"])
    if p is not None and p >= 70:
        trotz = R["ws"] is not None and R["ws"] >= 60
        out.append(_hl("mix", "Viel Kohle und Gas", 1.8 * (p - 50), -1, [
            f"{'Trotzdem liefen' if trotz else 'Dafür liefen'} viele Kohle- und Gaskraftwerke, sie lieferten {anteil} Prozent des Stroms."], **mix_daten))
    elif p is not None and p <= 30:
        out.append(_hl("mix", "Wenig Kohle und Gas", 1.8 * (50 - p), 1, [
            f"Kohle und Gas lieferten nur {gw(x['fossil'])} Gigawatt, üblich sind {gw(m['fossil'])}."], **mix_daten))
    # Preis
    if preis:
        p, hoch = R["preis"], max(preis["stunden"], key=lambda z: z[1])
        daten = {"wert": round(preis["mittel"], 1), "mittel": m["preis"] and round(m["preis"], 1), "stunden": [[t, round(v, 2)] for t, v in preis["stunden"]]}
        if p is not None and p >= 70:
            mehr = None
            if last and all(t in last["stunden"] for t, _ in preis["stunden"]):      # GW für eine Stunde mal ct/kWh = 10.000 €
                mehr = millionen(sum(last["stunden"][t] * (v - m["preis"]) for t, v in preis["stunden"]) * 1e4)
            out.append(_hl("preis", "Teurer Strom", 1.8 * (p - 50) + (20 if hoch[1] >= 30 else 0), -1, [
                f"Strom war teuer: an der Börse im Schnitt {zahl(preis['mittel'], 1)} Cent, um {uhr(hoch[0])} sogar {zahl(hoch[1], 1)}.",
                mehr and f"Für ganz Deutschland macht das {mehr} mehr als üblich."], **daten))
        elif p is not None and p <= 30:
            out.append(_hl("preis", "Billiger Strom", 1.8 * (50 - p), 1, [
                f"Strom war billig: an der Börse im Schnitt {zahl(preis['mittel'], 1)} Cent, üblich sind {zahl(m['preis'], 1)}."], **daten))
        if preis["negativ"] >= .75:
            geld = nachbar and nachbar.get("draufgezahlt") and millionen(nachbar["draufgezahlt"])
            out.append(_hl("preis", "Zu viel Strom", min(110, 65 + 5 * preis["negativ"]), -1, [
                f"{gross(anzahl(preis['negativ'], 'Stunde', 'Stunden'))} lang gab es zu viel Strom: Der Preis fiel unter null, wer Strom abnahm, bekam Geld dazu.",
                geld and f"Allein beim Strom fürs Ausland waren das {geld}."], **daten))
    # Ausland
    if nachbar and last:
        sal, land = nachbar["saldo"], nachbar["land"]
        daten = {"saldo": round(sal, 1), "land": [[energy.EU_NAMES[c], round(v, 2)] for c, v in land]}
        teil = 100 * sal / last["mittel"]
        if teil >= 12:
            geld = nachbar.get("importwert") and millionen(nachbar["importwert"])
            out.append(_hl("nachbarn", "Viel Import", min(110, 45 + 2.5 * teil), -1, [
                f"{zahl(teil)} Prozent des Stroms kamen aus dem Ausland, am meisten aus {AUS.get(land[0][0], energy.EU_NAMES[land[0][0]])}.",
                geld and f"Zum Börsenpreis gerechnet kostete das {geld}."], **daten))
        elif teil <= -12:
            out.append(_hl("nachbarn", "Viel Export", min(90, 30 - 2.5 * teil), 0, [
                f"Deutschland hat viel Strom verkauft: im Schnitt {gw(-sal)} Gigawatt, am meisten {NACH.get(land[-1][0], 'nach ' + energy.EU_NAMES[land[-1][0]])}."], **daten))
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
                f"Ab {'49,8' if tief >= hoch else '50,2'} Hertz wird es ernst." if a < .2 else "Das ist ein Alarmzeichen für das ganze europäische Netz."],
                stunden=hz["verlauf"], wert=round(v, 2), t=t))
    if len(out) < 2:
        da = {h["art"] for h in out}
        if "wind" not in da and "mehrwind" not in da:
            out.append(_hl("wind", "Wind", -1, 0, [f"Der Wind brachte im Schnitt {gw(x['wind'])} Gigawatt" + (f", üblich sind {gw(m['wind'])}." if m["wind"] else ".")], **verteilt("wind")))
        if "mix" not in da:
            out.append(_hl("mix", "Kohle und Gas", -2, 0, [f"Kohle und Gas lieferten {anteil} Prozent des Stroms."], **mix_daten))
    return out


def waehle(hl, gut):
    """Die wichtigsten Highlights in Sprechreihenfolge: erst, was zum Urteil passt, dann das andere mit „Aber“ davor.
    gut: Urteil des Tages (True gut, False schlecht, None mittel oder unbekannt: dann nach Gewicht)."""
    hl = sorted(hl, key=lambda h: -h["gewicht"])
    nimm, n = [], 0
    for h in hl:
        laenge = sum(len(s) for s in h["saetze"])
        if len(nimm) >= 2 and (n + laenge > ZEICHEN or len(nimm) >= 4 or h["gewicht"] < 0):
            continue
        nimm.append(h)
        n += laenge
    if gut is None:
        return nimm
    passt = [h for h in nimm if h["richtung"] != (-1 if gut else 1)]
    andere = [h for h in nimm if h not in passt]
    if passt and andere:
        s = andere[0]["saetze"]
        andere[0]["saetze"] = [("Aber es gab auch ein Problem." if gut else "Es gab auch etwas Gutes."), *s]
    return passt + andere
