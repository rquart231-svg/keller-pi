"""Tagesbericht „Volt“: Urteil, Texte, Ausfälle, Ablage, Figur (Nutzerwunsch 25.12.2026)."""
import base64
import json
import re
import shutil
import subprocess
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import requests
from fastapi import HTTPException

import bericht
import energy
import factsx
import highlights

ROOT = Path(__file__).resolve().parents[2]
braucht_node = pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
TAG = date(2026, 12, 24)


def tage(letzter, n=365, tag=TAG):
    """n Vergleichstage mit gleichmäßig verteilten Werten 0..1, dann der Berichtstag."""
    out = []
    for i in range(n):
        q = ((i * 137) % n) / n                    # gut gemischt, 0 = schlechtester Tag
        wind, sonne, fossil = 2 + 38 * q, 1 + 18 * q, 45 - 40 * q
        out.append({"d": tag - timedelta(days=n - i), "wind": wind, "sonne": sonne, "ws": wind + sonne, "fossil": fossil, "erz": 60.0,
                    "ws_pct": 100 * (wind + sonne) / 60, "fossil_pct": 100 * fossil / 60, "co2": 600 - 500 * q, "preis": 20 - 18 * q})
    return out + [{"d": tag, "quelle": "SMARD Tageswerte", "erz": 60.0, "ws": letzter["wind"] + letzter["sonne"],
                   "ws_pct": 100 * (letzter["wind"] + letzter["sonne"]) / 60,
                   "fossil_pct": 100 * letzter["fossil"] / 60, **letzter}]


GUT = {"wind": 39.5, "sonne": 18.9, "fossil": 6.0, "co2": 110.0, "preis": 2.3}
SCHLECHT = {"wind": 2.2, "sonne": 1.1, "fossil": 44.5, "co2": 590.0, "preis": 19.8}


def stundenmix(tag=TAG, wind=20000, sonne=5000):
    t = energy.local_day(tag.isoformat())[1]
    return [{"t": t + h * 3600, "mw": {"Wind": wind, "Solar": sonne, "Gas": 9000 + (3000 if h == 1 else 0), "Braunkohle": 8000, "Biomasse": 4000}} for h in range(24)]


def preis(w, tag=TAG, negativ=0):
    t = energy.local_day(tag.isoformat())[1]
    return {"mittel": w, "stunden": [(t + h * 3600, w + (5 if h == 17 else 0)) for h in range(24)], "negativ": negativ}


def last(w=57.0, tag=TAG):
    t = energy.local_day(tag.isoformat())[1]
    return {"mittel": w, "stunden": {t + h * 3600: w for h in range(24)}}


def text(b):
    return " ".join(s for z in b["szenen"] for s in z["saetze"])


@pytest.mark.parametrize("werte,wort,stufe", [(GUT, "sehr gut", 4), (SCHLECHT, "sehr schlecht", 0),
                                              ({"wind": 21, "sonne": 10, "fossil": 25, "co2": 350, "preis": 11}, "mittelmäßig", 2)])
def test_urteil_ist_offen(werte, wort, stufe):
    u = bericht.urteil(tage(werte))
    assert (u["wort"], u["stufe"], u["von"]) == (wort, stufe, 366)
    assert len(u["jahr"]) == 366 and u["jahr"][-1][0] == "2026-12-24"


def test_bester_und_schlechtester_tag():
    alle = {"wind": 99, "sonne": 50, "fossil": 0, "co2": 0, "preis": -5}
    assert bericht.urteil(tage(alle))["platz"] == 1 and bericht.urteil(tage(alle))["punkte"] == 100
    assert "der beste seit einem Jahr" in text(bericht.baue(tage(alle)))
    keiner = {"wind": 0, "sonne": 0, "fossil": 80, "co2": 900, "preis": 90}
    u = bericht.urteil(tage(keiner))
    assert (u["platz"], u["punkte"], u["stufe"]) == (366, 0, 0)


def test_fuenf_gleich_grosse_gruppen():
    alle = tage(GUT)
    stufen = [bericht.urteil(alle[:-1] + [{**x, "d": TAG}])["stufe"] for x in alle[:-1:5]]
    assert all(12 <= stufen.count(s) <= 17 for s in range(5)), [stufen.count(s) for s in range(5)]


def test_zu_wenige_tage_oder_fehlender_preis():
    b = bericht.baue(tage(GUT, n=100))
    assert b["wort"] is None and "fehlen mir noch Vergleichstage" in text(b) and "üblich" not in text(b) and len(b["szenen"]) == 4
    ohne = tage({**GUT, "preis": None})
    u = bericht.urteil(ohne)
    assert set(u["noten"]) == {"ws_pct", "fossil_pct"} and u["wort"] == "sehr gut"
    b = bericht.baue([{**x, "preis": None} for x in ohne[:-1]] + [{**ohne[-1], "preis": 8.2}], stundenmix(), preis(8.2), last())
    assert "Preisvergleich mit dem Jahr" in b["fehlt"]
    b = bericht.baue(ohne)
    assert "Börse" not in text(b)
    assert set(b["fehlt"]) == {"Börsenpreis", "Nachbarländer", "Strommix je Stunde", "Verbrauch", "Netzeingriffe", "Netzfrequenz", "Wind der Nachbarländer", "Wind je Region"}


def szene(b, art):
    return next((z for z in b["szenen"] if z["art"] == art), None)


def test_schlechter_tag_kurz_und_mit_gruenden():
    b = bericht.baue(tage(SCHLECHT), stundenmix(wind=2200, sonne=1100), preis(19.8), last())
    t = text(b)
    assert "war ein sehr schlechter Tag" in t and "Flaute: Der Wind brachte im Schnitt nur 2,2 Gigawatt, üblich sind 21." in t
    assert "Selbst zehnmal so viele Windräder hätten nicht gereicht. An Land ist nur Platz für gut doppelt so viele vorgesehen." in t
    assert "74 Prozent des Stroms" in t and "im Schnitt 19,8 Cent, um 17 Uhr sogar 24,8." in t
    assert "rund 120 Millionen Euro mehr als üblich" in t      # 57 GW x 24 h x (20,008 - 11,02) ct = 122,9 Mio. €
    assert bericht.stumm(bericht.saetze(b))["dauer"] < 60 and "GWh" not in t and "gestern" not in t
    json.dumps(b, allow_nan=False)


@pytest.mark.parametrize("wind,erwartet", [(5000, "Selbst zehnmal so viele"), (10000, "Selbst viermal so viele"), (14000, "Selbst doppelt so viele"), (27000, None)])
def test_haetten_mehr_windraeder_gereicht(wind, erwartet):
    """Verbrauch 57 GW, dazu 1 GW Sonne und 4 GW Biomasse: zehnmal 5 sind 55, viermal 10 sind 45, viermal 14 sind 61, doppelt 27 sind 59 GW."""
    w = {**SCHLECHT, "wind": 7}
    z = szene(bericht.baue(tage(w), stundenmix(wind=wind, sonne=1000), None, last()), "mehrwind")
    assert (z is None) == (erwartet is None)
    if z:
        assert erwartet in z["saetze"][1] and ("Platz" in z["saetze"][1]) == (wind <= 10000) and [round(b[1]) for b in z["daten"]["balken"]] == [round((k * wind + 5000) / 1000) for k in (1, 2, 4, 10)]


def test_doppelter_wind_reicht_nur_im_schnitt():
    mix = stundenmix(wind=27000, sonne=1000)
    for h in mix[:3]:
        h["mw"]["Wind"] = 6000
    for h in mix[3:]:
        h["mw"]["Wind"] = 31000
    t = text(bericht.baue(tage({**SCHLECHT, "wind": 7}), mix, None, last()))
    assert "mit doppelt so vielen Windrädern hätte drei Stunden lang Strom gefehlt" in t
    for h in mix[:4]:
        h["mw"]["Wind"] = 1000
    assert "Selbst zehnmal so viele Windräder hätten vier Stunden lang nicht gereicht." in text(bericht.baue(tage({**SCHLECHT, "wind": 7}), mix, None, last()))
    assert szene(bericht.baue(tage(SCHLECHT), mix[:20] + [{**mix[20], "t": 5}], None, last()), "mehrwind") is None    # Stunde ohne Verbrauch


def test_erneuerbare_allein():
    mix = stundenmix(wind=40000, sonne=20000)
    for h in mix[:11]:
        h["mw"]["Solar"] = 0
    assert "13 Stunden lang hätten Wind, Sonne, Biomasse und Wasser allein den Verbrauch gedeckt, über den ganzen Tag zu 90 Prozent." in text(bericht.baue(tage(GUT), mix, None, last()))
    assert "Rund um die Uhr" in text(bericht.baue(tage(GUT), mix, None, last(40)))
    assert "23 Stunden lang" in text(bericht.baue(tage(GUT), mix[:23], None, {**last(40), "stunden": dict(list(last(40)["stunden"].items())[:23])}))            # eine Stunde fehlt im Strommix


def test_import_export_und_was_es_kostete():
    n = lambda s, l, **k: text(bericht.baue(tage(SCHLECHT), [], None, last(), {"saldo": s, "land": l, **k}))
    t = n(11.4, [("ch", 8.0), ("fr", 3.4)], importwert=47.2e6)
    assert "20 Prozent des Stroms kamen netto aus dem Ausland, am meisten aus der Schweiz. Das kostete an der Börse rund 45 Millionen Euro, Verkäufe schon abgezogen." in t
    assert "Ausland" not in n(2, [("fr", 2)]) and "verkauft" not in n(-3, [("fr", -3)])         # unauffällig
    export = lambda e: n(-8, [("fr", -1), ("nl", -7)], importwert=e)
    assert "im Schnitt 8,0 Gigawatt, am meisten in die Niederlande. Das brachte an der Börse rund 12 Millionen Euro, Einkäufe schon abgezogen." in export(-12e6)
    assert "Trotzdem blieb unterm Strich ein Minus von rund 3 Millionen Euro." in export(3e6)       # verschenkt bei Preisen unter null
    assert "unterm Strich fast nichts." in export(1e5) and "fast nichts" not in export(None)
    assert "Trotzdem blieb ein Plus von rund 2 Millionen Euro" in n(5, [("fr", 5)], importwert=-2e6)


def test_negative_preise():
    n = {"saldo": -2, "land": [("fr", -2)], "draufgezahlt": 1.2e6}
    t = text(bericht.baue(tage(GUT), [], preis(2.3, negativ=3), last(), n))
    assert "Aber es gab auch ein Problem. Drei Stunden lang gab es zu viel Strom" in t and "rund eine Million Euro" in t
    assert "Millionen" not in text(bericht.baue(tage(GUT), [], preis(2.3, negativ=3), last(), {**n, "draufgezahlt": 2e5}))
    p = {**preis(2.3, negativ=3), "stunden": [(t, -1 if i < 3 else 5) for i, (t, _) in enumerate(preis(1)["stunden"])]}
    assert "Trotzdem lieferten Kohle und Gas noch 18 Gigawatt." in text(bericht.baue(tage({**GUT, "wind": 21}), stundenmix(), p, last()))
    assert "zu viel Strom" not in text(bericht.baue(tage(GUT), [], preis(2.3, negativ=.5), last(), n))


def test_netzeingriffe():
    n = lambda w, oeko=.8, tage_=200: szene(bericht.baue(tage(GUT), [], None, last(), None, {"runter": w, "oeko": w * oeko, "reihe": [i / 50 for i in range(tage_)] + [w]}), "netz")
    z = n(3.9)
    assert z["saetze"][1:] == ["Die Leitungen waren überlastet: Im Schnitt mussten 3,9 Gigawatt gedrosselt werden, vor allem Ökostrom.",
                               "So viele Eingriffe gibt es nur an 2 von 100 Tagen."] and z["laune"] == -1
    assert "vor allem Kraftwerke" in n(9, .2)["saetze"][1] and "nur an einem von 100" in n(9)["saetze"][2]
    assert n(2) is None and n(9, tage_=40) is None                           # nicht auffällig, zu wenige Vergleichstage


@pytest.mark.parametrize("tief,hoch,erwartet", [(49.93, 50.06, None), (49.87, 50.06, "fiel die Frequenz auf 49,87 Hertz"), (49.95, 50.16, "stieg die Frequenz auf 50,16"),
                                                (49.75, 50.1, "Alarmzeichen")])
def test_frequenz(tief, hoch, erwartet):
    t = energy.local_day("2026-12-24")[1]
    z = szene(bericht.baue(tage(GUT), hz={"min": (t + 6 * 3600, tief), "max": (t + 22 * 3600, hoch), "verlauf": [[t, 50.0], [t + 6 * 3600, tief]]}), "frequenz")
    assert (z is None) if erwartet is None else erwartet in " ".join(z["saetze"])


def test_rekorde():
    alle = tage({**GUT, "wind": 45})
    assert highlights.seit(alle, "wind", 1) == "So viel gab es ein ganzes Jahr lang nicht."
    alle[-41]["wind"] = 50                                                   # vor 40 Tagen
    assert highlights.seit(alle, "wind", 1) == "So viel gab es zuletzt vor sechs Wochen."
    alle[-100]["wind"], alle[-41]["wind"] = 50, 1
    assert highlights.seit(alle, "wind", 1) == "So viel gab es zuletzt vor drei Monaten."
    alle[-10]["wind"] = 50
    assert highlights.seit(alle, "wind", 1) is None


def test_auswahl_ist_kurz_und_geordnet():
    h = lambda t, g, r, n=90, **k: {"art": t, "thema": t, "gruppe": k.get("gruppe", t), "gewicht": g, "richtung": r, "saetze": ["x" * n]}
    w = highlights.waehle([h("a", 50, 1), h("b", 90, -1), h("c", 80, 1), h("d", 70, 1), h("e", 60, 1)], True)
    assert [x["art"] for x in w] == ["c", "d", "e", "b"] and w[-1]["saetze"][0] == "Aber es gab auch ein Problem."
    assert [x["art"] for x in highlights.waehle([h("a", 50, 1, 300), h("b", 90, 1, 300), h("c", 40, 1, 300)], True)] == ["b", "a"]
    namen = lambda *a: [x["art"] for x in highlights.waehle(*a)]
    zwei = highlights.waehle([h("a", 90, 1), h("b", 80, -1), h("c", 70, -1)], True)
    assert zwei[1]["saetze"][0] == "Aber es gab auch Probleme."
    # Aus einer Gruppe nur eins; was gestern dran war, tritt zurück
    assert namen([h("a", 90, 1, gruppe="g"), h("b", 80, 1, gruppe="g"), h("c", 50, 1)], True) == ["a", "c"]
    viele = [h(x, g, 1) for x, g in (("a", 90), ("b", 80), ("c", 75), ("d", 72), ("e", 70))]
    assert namen(viele, True) == ["a", "b", "c", "d"] and namen(viele, True, [["b"]]) == ["a", "c", "d", "e"]
    # Nicht einseitig: Die stärkste Gegenseite verdrängt den schwächsten Punkt, aber nur, wenn sie wirklich auffiel
    assert namen([*viele, h("x", 45, -1)], True) == ["a", "b", "c", "x"] and namen([*viele, h("x", 30, -1)], True) == ["a", "b", "c", "d"]
    assert "Etwas" not in str(highlights.waehle([h("a", 50, 1), h("b", 90, -1)], None))


def regeln(w, mix=None, p=None, l=None, nachbar=None, hz=None, eu=None, alle=None):
    return {h["thema"]: h for h in highlights.alle(alle or tage(w), mix or [], p, l, nachbar, None, hz, eu)}


def test_schwaechste_stunde_sagt_wer_geliefert_hat():
    mix = stundenmix(wind=20000, sonne=0)
    mix[5]["mw"]["Wind"] = 1140                                             # 2 % von 57 GW um 5 Uhr
    s = lambda **k: " ".join(regeln(GUT, mix, None, last(), **k)["stunde"]["saetze"])
    assert s() == "Um 5 Uhr deckten Wind und Sonne nur 2 Prozent des Verbrauchs. Von 57 Gigawatt kamen 17 aus Kohle und Gas."
    assert s(nachbar={"saldo": 1, "land": [("fr", 1)], "stunden": {mix[5]["t"]: 14.2}}).endswith("kamen 17 aus Kohle und Gas und 14 aus dem Ausland.")
    mix[5]["mw"]["Wind"] = 200
    assert "nicht einmal ein Prozent" in s()
    mix[5]["mw"]["Wind"] = 5000                                             # 9 %: eine normale windarme Nacht
    assert "stunde" not in regeln(GUT, mix, None, last())


def test_speicher_kernkraft_und_schneller_wechsel():
    r = regeln({**SCHLECHT, "fossil": 40}, stundenmix(wind=2200, sonne=1100), None, last())
    # 57 GW Verbrauch - 2,2 - 1,1 - 4 = 49,7 GW mal 24 h = 1.193 GWh, geteilt durch 40 + 36 GWh = 15,7
    assert "16-mal so viele Batterien und Pumpspeicher wie heute" in r["speicher"]["saetze"][1] and r["speicher"]["daten"]["balken"][0][1] == 1193
    assert "rund 10 Prozent davon ersetzen" in r["kernkraft"]["saetze"][0]                     # 4 von 40 GW
    assert not {"speicher", "kernkraft"} & set(regeln(GUT, stundenmix(), None, last()))
    mix = stundenmix(wind=10000, sonne=0)
    for h, v in ((16, 40000), (17, 25000), (18, 8000)):
        mix[h]["mw"]["Solar"] = v
    r = regeln(GUT, mix, None, last())["rampe"]
    assert r["saetze"] == ["Ab 16 Uhr mussten Kraftwerke, Speicher und Importe in drei Stunden 40 Gigawatt zusätzlich liefern, weil die Sonne nachließ."]
    assert "rampe" not in regeln(GUT, mix[:17] + mix[18:], None, last())      # Stunde fehlt: keine drei Stunden am Stück
    mix[16]["mw"]["Solar"] = 25000
    assert "rampe" not in regeln(GUT, mix, None, last())


def test_solarwert_preisspanne_und_minuspreise():
    mix, p = stundenmix(sonne=0), preis(10)
    for h in (11, 12, 13):
        mix[h]["mw"]["Solar"] = 30000
        p["stunden"][h] = (p["stunden"][h][0], 2)
    assert "nur 2,0 Cent" in regeln(GUT, mix, p, last())["solarwert"]["saetze"][0]
    p["stunden"][12] = (p["stunden"][12][0], -3.9)
    assert "fast nichts wert" in regeln(GUT, mix, p, last())["solarwert"]["saetze"][0]
    p["stunden"][12] = (p["stunden"][12][0], -25)
    r = regeln(GUT, mix, p, last())
    assert "kostete sogar Geld" in r["solarwert"]["saetze"][0]
    assert r["spanne"]["saetze"][0] == "Der Strompreis fuhr Achterbahn: minus 25,0 Cent um 12 Uhr, 15,0 Cent um 17 Uhr."
    assert "solarwert" not in regeln(SCHLECHT, mix, p, last())                # im Winter ohne Sonne kein Thema
    assert "minus 3,0 Cent" in regeln({**GUT, "preis": -3}, [], preis(-3))["billig"]["saetze"][0]


def test_tage_in_folge_und_flaute_nebenan():
    alle = tage(SCHLECHT)
    alle[-4]["ws"] = 60
    for x in alle[-3:]:
        x["ws"] = 5
    assert "Schon drei Tage in Folge liefern Wind und Sonne weniger als halb so viel" in regeln(None, alle=alle)["serie"]["saetze"][0]
    assert "serie" not in regeln(None, alle=alle[:-6] + alle[-5:-4] + alle[-3:-2] + alle[-1:])          # ein Tag fehlt: keine Reihe
    alle[-2]["ws"] = 40
    assert "serie" not in regeln(None, alle=alle)
    eu = lambda *p: regeln(SCHLECHT, eu=[(n, v) for n, v in zip(("Polen", "Dänemark", "Frankreich", "Belgien", "Schweden"), p)]).get("europa")
    assert eu(20, 30, 40, 80, 120)["saetze"] == ["Die Flaute reichte über Deutschland hinaus: In drei von fünf geprüften Ländern ringsum gab es nicht einmal halb so viel Windstrom wie üblich."]
    assert "In allen fünf geprüften Ländern" in eu(20, 30, 40, 40, 49)["saetze"][0]
    assert eu(20, 80, 90, 100, 110)["saetze"] == ["Die Flaute traf vor allem Deutschland: In vier von fünf geprüften Ländern ringsum gab es ungefähr so viel Windstrom wie üblich oder mehr."] and eu(20, 80, 90, 100, 110)["richtung"] == 0
    assert eu(20, 40, 90, 100, 110) is None and eu(51, 52, 53, 54, 55) is None and eu(20, 30, 40) is None and "europa" not in regeln(GUT, eu=[("Polen", 1)] * 5)


def test_wind_nebenan_im_verhaeltnis_zum_eigenen_jahr(monkeypatch):
    je = {(c, (TAG - timedelta(days=i)).isoformat()): {"Wind": 0 if i % 365 else 30000, "Gas": 9} if c == "lu" else {"Wind": 96000 if i else 24000, "Gas": 9}
          for c in ("fr", "pl", "dk", "nl", "lu", "es") for i in range(366)}
    for x in je.values():
        x["Gas"] = 400000
    monkeypatch.setattr(energy, "eu_days", lambda a, b: je)
    monkeypatch.setattr(bericht, "_NEBENAN", {})
    assert bericht.wind_nebenan(TAG) == [(n, 25) for n in ("Frankreich", "Polen", "Dänemark", "Niederlande")]     # Luxemburg: kaum Wind, Spanien: kein Nachbar
    bericht._NEBENAN.clear()
    for i in range(366):                                                       # Windland: Bei Flaute sinkt auch die Summe, das ist keine Lücke
        je["dk", (TAG - timedelta(days=i)).isoformat()] = {"Wind": 53000 if i else 7000, "Gas": 38000 if i else 52000}
    assert dict(bericht.wind_nebenan(TAG))["Dänemark"] == pytest.approx(13.2, abs=.1)
    je["fr", TAG.isoformat()] = {"Wind": 10000, "Gas": 170000}               # erst zehn Stunden gemeldet: keine Flaute, sondern eine Lücke
    assert len(bericht.wind_nebenan(TAG)) == 4                                 # eine Stunde gemerkt
    bericht._NEBENAN.clear()
    assert bericht.wind_nebenan(TAG) is None


def test_stabiles_netz_und_treibhausgase():
    hz = lambda a: {"min": (0, 50 - a), "max": (0, 50 + a / 2), "verlauf": [[0, 50.0]]}
    assert regeln(GUT, hz=hz(.05))["stabil"]["saetze"] == ["Das Netz lief stabil: Die Frequenz wich über Minuten gemittelt höchstens rund 0,05 Hertz ab."]
    assert "stabil" not in regeln(GUT, hz=hz(.07))
    assert "so sauber wie selten: 110 Gramm" in regeln(GUT)["co2"]["saetze"][0] and "klimaschädlicher" in regeln(SCHLECHT)["co2"]["saetze"][0]


def test_seltenheit_im_schluss():
    assert "Prozent" in text(bericht.baue(tage(GUT))) and "Mehr war es nur an" in text(bericht.baue(tage({**GUT, "wind": 36})))
    assert "Weniger war es nur an" in text(bericht.baue(tage({**SCHLECHT, "wind": 5}))) and "war es nur an" not in text(bericht.baue(tage({**GUT, "wind": 21, "sonne": 10})))


def test_ruhiger_tag_hat_trotzdem_zwei_punkte():
    b = bericht.baue(tage({"wind": 21, "sonne": 10, "fossil": 25, "co2": 350, "preis": 11}), stundenmix(), preis(11), last())
    assert [z["art"] for z in b["szenen"]] == ["start", "wind", "mix", "fazit"] and "mittelmäßig" in text(b)


def test_alle_formulierungen_ohne_ausreisser():
    """Ein Jahr lang verschiedene Tage bauen: keine leeren oder kaputten Sätze, höchstens rund eine Minute."""
    for k in range(0, 365, 5):
        d = TAG + timedelta(days=k)
        q = (k * 7 % 100) / 100
        w = {"wind": 1 + 45 * q, "sonne": 25 * ((k * 3) % 100) / 100, "fossil": 50 * (1 - q), "co2": 300, "preis": 30 - 32 * q}
        t = energy.local_day(d.isoformat())[1]
        b = bericht.baue(tage(w, tag=d), stundenmix(d, wind=w["wind"] * 1000), preis(w["preis"], d, negativ=k % 9), last(50, d),
                         {"saldo": k % 40 - 20, "land": [("dk", 9), ("nl", -9)], "importwert": 3e7, "draufgezahlt": 2.4e6},
                         {"runter": k % 11, "oeko": 1, "reihe": [i % 9 for i in range(365)] + [k % 11]},
                         {"min": (t, 49.99 - (k % 13) / 50), "max": (t, 50.01), "verlauf": [[t, 50.0], [t + 600, 49.9]]},
                         [(n, (k * 11 + 30 * i) % 150) for i, n in enumerate(("Polen", "Dänemark", "Frankreich", "Belgien", "Schweden"))])
        for s in bericht.saetze(b):
            assert s["text"].strip() == s["text"] and s["text"][-1] in ".!?:" and "  " not in s["text"], s
            assert not re.search(r"\bde[nr] \d+\.|CO₂|−|„|\b1 Uhr|None|nan|\bein[e]? Stunden", s["text"]), s
        assert bericht.stumm(bericht.saetze(b))["dauer"] < 70 and 4 <= len(b["szenen"]) <= 6


def test_aussprache():
    g = bericht.gesprochen
    assert g("Wir schauen auf Donnerstag, den 24. Dezember.") == "Wir schauen auf Donnerstag, den vierundzwanzigsten Dezember."
    assert g("Freitag, der 1. Mai, war") == "Freitag, der erste Mai, war" and g("Freitag, den 1. Mai") == "Freitag, den ersten Mai"
    assert g("den 31. Januar") == "den einunddreißigsten Januar"
    assert g("um 1 Uhr, um 21 Uhr") == "um ein Uhr, um 21 Uhr" and "C O zwei" in g("168 Gramm CO₂")
    for x in ("im Schnitt 18,1 Cent je", "im Schnitt 5,1 Gigawatt", "mit 21,1 Gigawatt", "mit 11 Gigawatt"):
        assert g(x) == x
    assert g("im Schnitt 1 Gigawatt") == "im Schnitt ein Gigawatt" and len(bericht.ORD) == 32


def test_tageslaenge_bei_zeitumstellung(monkeypatch):
    assert (bericht.stunden(date(2026, 3, 29)), bericht.stunden(date(2026, 10, 25)), bericht.stunden(TAG)) == (23, 25, 24)
    x = lambda q: [(date(2026, 3, 29), 50, 60, q, {"Wind": 230000, "Gas": 230000, "Solar": 1}, None)]
    monkeypatch.setattr(bericht, "smard_preise", dict)
    monkeypatch.setattr(energy, "mix_daily", lambda: x("SMARD Tageswerte"))
    assert bericht.tageswerte()[0]["wind"] == pytest.approx(10)            # 230 GWh in 23 h
    monkeypatch.setattr(energy, "mix_daily", lambda: x("Energy-Charts"))
    assert bericht.tageswerte()[0]["wind"] == pytest.approx(230 / 24)      # aus Stundenmitteln mal 24 gerechnet


def test_vergleich_nur_mit_den_365_tagen_davor(monkeypatch):
    monkeypatch.setattr(bericht, "smard_preise", lambda: {"2026-12-24": 8.2})
    monkeypatch.setattr(energy, "mix_daily", lambda: [(TAG - timedelta(days=i), 50, 60, "SMARD", {"Wind": 24000 * (i + 1), "Solar": 1}, None) for i in range(800, -1, -1)])
    t = bericht.tageswerte()
    assert len(t) == 366 and t[-1]["d"] == TAG and t[-1]["wind"] == pytest.approx(1) and t[-1]["preis"] == 8.2
    assert bericht.tageswerte(TAG - timedelta(days=3))[-1]["d"] == TAG - timedelta(days=3)


class Antwort:
    def __init__(self, j):
        self.j = j

    def raise_for_status(self):
        pass

    def json(self):
        return self.j


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    monkeypatch.setattr(bericht, "DATA", str(tmp_path / "b"))
    monkeypatch.setattr(bericht.smard_preise, "fehler", 0)
    return tmp_path / "b"


def sprecher(url, json=None, timeout=None):
    n = len(json["saetze"])
    return Antwort({"zeiten": [[i, i + .8] for i in range(n)], "dauer": n, "mund": "00" * 25 * n, "fps": 25, "mp3": base64.b64encode(b"ID3ton").decode()})


def test_smard_einheiten_und_ausfall(ablage, monkeypatch):
    ms = energy.local_day("2026-12-24")[1] * 1000

    def get(url, **k):
        if "index" in url:
            return Antwort({"timestamps": [1, 2]})
        return Antwort({"series": [[ms, 82.0 if "/4169/" in url else 999.0], [ms + 864e5, None], [ms - 720 * 864e5, 50.0], [ms - 760 * 864e5, 60.0]]})
    monkeypatch.setattr(requests, "get", get)
    r = bericht.smard_preise()
    assert r["2026-12-24"] == 8.2 and len(r) == 3                                         # €/MWh -> ct/kWh

    def kaputt(*a, **k):
        raise requests.ConnectionError("weg")
    monkeypatch.setattr(requests, "get", kaputt)
    assert bericht.smard_preise() == r                                        # frisch genug: kein Abruf
    monkeypatch.setattr(time, "time", lambda t=time.time(): t + 86400)
    assert bericht.smard_preise() == r                       # alter Stand gilt weiter
    assert bericht.smard_preise.fehler > 0
    monkeypatch.setattr(bericht.smard_preise, "fehler", 0)
    monkeypatch.setattr(requests, "get", lambda u, **k: Antwort({"timestamps": [1], "series": [[ms, 82000.0]]}))
    assert bericht.smard_preise() == r                                       # Einheit plötzlich anders: nicht übernehmen


def test_ablauf_mit_und_ohne_stimme(ablage, monkeypatch):
    b = bericht.baue(tage(GUT), stundenmix(), preis(2.3), last(50))
    monkeypatch.setattr(bericht, "rechne", lambda tag=None, *a: json.loads(json.dumps(b)))
    aufrufe = []

    def stimme(url, json=None, timeout=None):
        aufrufe.append(json)
        if len(aufrufe) == 1:
            raise requests.ConnectionError("aus")
        n = len(json["saetze"])
        return Antwort({"zeiten": [[i, i + .8] for i in range(n)], "dauer": n, "mund": "00" * 25 * n, "fps": 25,
                        "mp3": base64.b64encode(b"ID3ton").decode()})
    monkeypatch.setattr(requests, "post", stimme)
    with pytest.raises(HTTPException):
        bericht.bericht()
    bericht.schritt()                                                       # Stimme aus: stumm, aber vollständig
    r = bericht.bericht()
    assert r["mp3"] is None and len(r["zeiten"]) == len(bericht.saetze(b)) and r["dauer"] > 20
    bericht.schritt()                                                       # nächster Versuch klappt
    r = bericht.bericht()
    assert r["mp3"] and Path(bericht.ton(r["mp3"].rsplit("/", 1)[1]).path).read_bytes() == b"ID3ton"
    assert bericht.kurz()["mp3"] == r["mp3"]
    bericht.schritt()
    assert len(aufrufe) == 2                                                # unverändert: nicht noch einmal sprechen
    b["szenen"][1]["saetze"][0] = "Neue Zahl."
    bericht.schritt()
    assert len(aufrufe) == 2                                                # nachgebesserte Zahlen erst nach Ablauf der Frist
    monkeypatch.setattr(bericht, "NACH_BESSERN", 0)
    monkeypatch.setattr(requests, "post", lambda *a, **k: Antwort({"zeiten": []}))
    bericht.schritt()
    assert bericht.bericht()["mp3"] == r["mp3"]                             # Stimme fällt aus: der alte Bericht behält seinen Ton
    monkeypatch.setattr(requests, "post", stimme)
    bericht.schritt()
    assert len(aufrufe) == 3 and bericht.bericht()["szenen"][1]["saetze"][0] == "Neue Zahl."
    assert len(list(ablage.glob("2026-12-24-*.mp3"))) == 1                  # der alte Ton ist weg
    ton = bericht.bericht()["mp3"]
    b["fehlt"], b["szenen"][1]["daten"]["neu"] = [], 1                      # gleicher Text: nur Hinweise und Zahlen erneuern, Ton bleibt
    bericht.schritt()
    r = bericht.bericht()
    assert (r["fehlt"], r["szenen"][1]["daten"]["neu"], r["mp3"], len(aufrufe)) == ([], 1, ton, 3) and r["zeiten"]
    b["fehlt"], b["szenen"][1]["saetze"][0] = ["Verbrauch"], "Dünner Text."  # Quelle fällt aus: der vollständigere Bericht bleibt
    bericht.schritt()
    r = bericht.bericht()
    assert (r["fehlt"], r["szenen"][1]["saetze"][0], r["mp3"], len(aufrufe)) == ([], "Neue Zahl.", ton, 3)


def test_unvertonter_bericht_wird_trotz_ausfall_gesprochen(ablage, monkeypatch):
    b = {**bericht.baue(tage(GUT)), "fehlt": []}
    monkeypatch.setattr(bericht, "rechne", lambda tag=None, *a: b)
    monkeypatch.setattr(requests, "post", lambda *a, **k: Antwort({"zeiten": []}))
    bericht.schritt()
    b = {**b, "fehlt": ["Verbrauch"], "szenen": b["szenen"][:1]}
    gesagt = []
    monkeypatch.setattr(bericht, "vertone", lambda x, fort=None: (gesagt.append(x) or b"ID3", {"zeiten": [], "dauer": 1}))
    bericht.schritt()
    assert len(gesagt[0]["szenen"]) > 1 and bericht.lade("2026-12-24")["ton"] and bericht.lade("2026-12-24")["fehlt"] == []


def test_blaettern_und_aufraeumen(ablage, monkeypatch):
    monkeypatch.setattr(requests, "post", sprecher)
    for i in range(bericht.KEEP + 3):
        d = TAG + timedelta(days=i)
        monkeypatch.setattr(bericht, "rechne", lambda tag=None, *a, d=d: bericht.baue(tage(GUT, tag=tag or d)))
        bericht.schritt()
    alle = bericht.vorhanden()
    assert len(alle) == bericht.KEEP + 3 and alle[-1] == (TAG + timedelta(days=bericht.KEEP + 2)).isoformat()      # Text bleibt
    assert len(list(ablage.glob("*.mp3"))) == bericht.KEEP and not bericht.lade(alle[0])["ton"] and bericht.lade(alle[-1])["ton"]
    assert max(p.stat().st_size for p in ablage.glob("*.json.gz")) < 9000                    # ein Jahr sind höchstens rund 3 MB
    r = bericht.bericht(alle[5])
    assert (r["zurueck"], r["vor"]) == (alle[4], alle[6]) and bericht.bericht()["vor"] is None
    uralt = ablage / f"{(date.today() - timedelta(days=500)).isoformat()}.json.gz"
    uralt.write_bytes(b"")
    bericht._aufraeumen()
    assert not uralt.exists()
    for boese in ("../../etc/passwd", "2026-12-24", "x.mp3"):
        with pytest.raises(HTTPException):
            bericht.ton(boese)
        with pytest.raises(HTTPException):
            bericht.bericht("../" + boese)


def test_luecken_im_preis(monkeypatch):
    s = energy.local_day("2026-12-24")[1]
    slots = [{"t": int(s) + i * 900, "spot": -1.0 if i < 6 else 10.0} for i in range(96)]
    monkeypatch.setattr(energy, "prices", lambda d: {"slots": slots})
    p = bericht.preis_tag(TAG)
    assert p["negativ"] == 1.5 and len(p["stunden"]) == 24 and p["mittel"] == pytest.approx((90 * 10 - 6) / 96)
    for x in slots[20:26]:
        x["spot"] = None
    assert bericht.preis_tag(TAG) is None


def test_nachbarn_nur_wenn_kein_land_fehlt(monkeypatch):
    monkeypatch.setattr(bericht, "_geld", lambda d: {})
    monkeypatch.setattr(bericht.grid, "day_flows", lambda a, b: {("fr", "2026-12-24"): [48000, 0], ("pl", "2026-12-24"): [0, 24000]})

    def werte(tag, davor):
        monkeypatch.setattr(energy, "vm_instant", lambda q, t: [{"metric": {"__name__": "cbpf_flow_" + k}, "value": [t, str(v)]} for k, v in
                                                                (tag if "[86400s]" in q else davor).items()])
        return bericht.nachbarn(TAG)
    voll = {"fr": 96, "pl": 96, "sum": 96}
    davor = {"fr": 384, "pl": 384, "sum": 384}
    assert werte(voll, davor) == {"saldo": 1.0, "land": [("fr", 2.0), ("pl", -1.0)]}
    assert werte({**voll, "pl": 40}, davor) is None                         # Lücke bei einem Land
    assert werte(voll, {**davor, "ch": 288}) is None                        # Land fehlt ganz
    assert werte({}, {})["saldo"] == 1.0                                    # nur im Archiv: geprüfte Tagessummen


def test_geld_je_viertelstunde(monkeypatch):
    """8 Viertelstunden 10 GW Import zu 20 ct = 4 Mio. €, 8 Viertelstunden 5 GW Export zu -10 ct = 1 Mio. € draufgezahlt, zusammen 5."""
    s = int(energy.local_day("2026-12-24")[1])
    mw = [10000] * 8 + [-5000] * 8 + [0] * 80
    slots = [{"t": s + i * 900, "spot": 20.0 if i < 8 else -10.0 if i < 16 else 5.0} for i in range(96)]
    monkeypatch.setattr(energy, "prices", lambda d: {"slots": slots})
    monkeypatch.setattr(energy, "vm_range", lambda q, a, b, st: [{"values": [[a + i * st, str(v)] for i, v in enumerate(mw)]}])
    g = bericht._geld(TAG)
    assert (g["importwert"], g["draufgezahlt"]) == (pytest.approx(5e6), pytest.approx(1e6)) and set(g["stunden"].values()) == {10, -5, 0}
    monkeypatch.setattr(energy, "vm_range", lambda q, a, b, st: [{"values": [[a + i * st, str(v)] for i, v in enumerate(mw[:90])]}])
    assert bericht._geld(TAG) == {}


def test_frequenz_aus_minutenmitteln(monkeypatch):
    s = int(energy.local_day("2026-12-24")[1])
    fragen = []

    def werte(v):
        monkeypatch.setattr(energy, "vm_range", lambda q, a, b, st: fragen.append(q) or [{"values": [[a + i * st, str(x)] for i, x in enumerate(v)]}])
        return bericht.frequenz_tag(TAG)
    v = [50.0] * 1440
    v[362], v[363], v[364], v[700], v[900] = 49.88, 49.85, 49.86, 0.0, 50.4  # 6:03 Uhr tief; 0 Hz = Messlücke, 50,4 = einzelner Messfehler
    r = werte(v)
    assert fragen[-1].startswith("quantile_over_time(0.5,")                 # Median, damit ein Ausreißer die Minute nicht verfälscht
    assert r["min"] == (s + 363 * 60, 49.86) and r["max"][1] == 50 and len(r["verlauf"]) == 144 and [s + 360 * 60, 49.86] in r["verlauf"]
    assert werte([50.0] * 1000) is None


def test_verbrauch_je_stunde_passt_zum_strommix(monkeypatch):
    s = energy.local_day("2026-12-24")[1]
    monkeypatch.setattr(energy, "one", lambda q, t: 96 if "count" in q else 57000)
    monkeypatch.setattr(energy, "vm_range", lambda q, a, b, st: [{"values": [[a + i * st, "57000"] for i in range(int((b - a) // st) + 1)]}])
    w = bericht.last_tag(TAG)
    assert w["mittel"] == 57 and sorted(w["stunden"]) == [s + h * 3600 for h in range(24)]
    monkeypatch.setattr(energy, "one", lambda q, t: 80)
    assert bericht.last_tag(TAG) is None


def rd(von, bis, mwh, art="Erneuerbar", richtung="Wirkleistungseinspeisung reduzieren", grund="Strombedingter Redispatch", zone="UTC"):
    (a, b), (c, d) = von.split(), bis.split()
    return {"BEGINN_DATUM": a, "BEGINN_UHRZEIT": b, "ZEITZONE_VON": zone, "ENDE_DATUM": c, "ENDE_UHRZEIT": d, "ZEITZONE_BIS": zone,
            "GRUND_DER_MASSNAHME": grund, "RICHTUNG": richtung, "GESAMTE_ARBEIT_MWH": mwh, "PRIMAERENERGIEART": art}


def test_redispatch_je_tag():
    w = factsx.rd_je_tag([rd("23.12.2026 21:00", "24.12.2026 01:00", "48000"),                      # 22 bis 2 Uhr Ortszeit: je zur Hälfte
                          rd("24.12.2026 10:00", "24.12.2026 12:00", "24000,0", "Konventionell", zone="CET"),
                          rd("24.12.2026 10:00", "24.12.2026 12:00", "99999", richtung="Wirkleistungseinspeisung erhöhen"),
                          rd("24.12.2026 10:00", "24.12.2026 12:00", "99999", grund="Probefahrt (NetzRes)")])
    assert w == {"2026-12-23": [1.0, 1.0], "2026-12-24": [2.0, 1.0]}
    gut = [rd("24.12.2026 22:00", "24.12.2026 24:00", "24000", zone="CET")] * 30
    assert factsx.rd_je_tag(gut + [rd("24.12.2026 10:00", "- -", "9")]) == {"2026-12-24": [pytest.approx(30), pytest.approx(30)]}
    with pytest.raises(ValueError):
        factsx.rd_je_tag(gut + [rd("- -", "- -", "9")] * 3)


def test_redispatch_kaputter_monat_und_unmoegliche_tage(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(factsx, "RD_TAGE", str(tmp_path / "rd.json"))
    monkeypatch.setattr(factsx.redispatch_tage, "fehler", 0)
    uhr = [datetime(2026, 2, 21, 5, tzinfo=energy.TZ).timestamp()]
    monkeypatch.setattr(time, "time", lambda: uhr[0])
    abrufe = []

    def csv(name, a, b):
        abrufe.append(a[:7])
        gut = [rd(f"15.{a[5:7]}.{a[:4]} 10:00", f"15.{a[5:7]}.{a[:4]} 11:00", "24000")]
        return [rd("- -", "- -", "9")] if a[:7] == "2026-01" else gut + [rd("16.12.2025 10:00", "16.12.2025 11:00", "2400000")] if a[:7] == "2025-12" else gut
    monkeypatch.setattr(factsx, "_csv", csv)
    w = factsx.redispatch_tage(date(2026, 2, 20))
    assert set(w) == {"2026-02-15", "2025-12-15"}                            # Januar unlesbar, 100 GW an einem Tag unmöglich: der Rest zählt
    assert factsx.SRC["Netzeingriffe je Tag (netztransparenz)"]["ok"] is False
    monkeypatch.setattr(factsx, "_csv", lambda n, a, b: abrufe.append(a[:7]) or [])
    for tag, neu in ((date(2026, 2, 27), {"2026-02", "2026-01"}), (date(2026, 3, 30), {"2026-03", "2026-02", "2026-01"}),       # Dezember ist fertig, Januar dann auch
                     (date(2026, 4, 2), {"2026-04", "2026-03", "2026-02"}), (date(2026, 4, 4), {"2026-04", "2026-03"})):
        monkeypatch.setattr(factsx.redispatch_tage, "fehler", 0)
        uhr[0] = datetime(tag.year, tag.month, tag.day, 5, tzinfo=energy.TZ).timestamp()
        abrufe.clear()
        for _ in range(5):
            factsx.redispatch_tage(tag)
        assert {a for a in abrufe if a >= "2025-12"} == neu
    factsx.rd_je_tag([rd("24.12.2026 22:00", "24.12.2026 24:00", "24000", zone="CET")] * 30 + [rd("- -", "- -", "9")])
    assert "1 von 31 Zeilen unlesbar" in capsys.readouterr().out


def test_redispatch_laedt_wenig_und_ueberlebt_ausfall(tmp_path, monkeypatch):
    monkeypatch.setattr(factsx, "RD_TAGE", str(tmp_path / "rd.json"))
    monkeypatch.setattr(factsx.redispatch_tage, "fehler", 0)
    monkeypatch.setattr(time, "time", lambda: datetime(2026, 2, 21, 5, tzinfo=energy.TZ).timestamp())
    abrufe = []

    def csv(name, a, b):
        abrufe.append(a[:7])
        return [rd(f"15.{a[5:7]}.{a[:4]} 10:00", f"15.{a[5:7]}.{a[:4]} 11:00", "24000")]
    monkeypatch.setattr(factsx, "_csv", csv)
    assert factsx.redispatch_tage(date(2026, 2, 20)) and abrufe == ["2026-02", "2026-01", "2025-12"]
    for _ in range(4):
        w = factsx.redispatch_tage(date(2026, 2, 20))
    assert len(abrufe) == 13 and abrufe[-1] == "2025-02" and len(w) == 13 and w["2026-02-15"] == [1.0, 1.0]
    monkeypatch.setattr(bericht, "stunden", lambda d: 24)
    assert bericht.netz_tag(date(2026, 2, 15))["vorlaeufig"] is False and bericht.netz_tag(date(2026, 2, 15))["reihe"] == [1.0] * 13 and bericht.netz_tag(date(2026, 2, 16)) is None

    def weg(*a):
        abrufe.append("weg")
        raise requests.ConnectionError("weg")
    monkeypatch.setattr(factsx, "_csv", weg)
    monkeypatch.setattr(time, "time", lambda t=time.time(): t + 7 * 3600)
    assert factsx.redispatch_tage(date(2026, 2, 20)) == w and factsx.redispatch_tage(date(2026, 2, 20)) == w
    assert abrufe.count("weg") == 1                                        # nach einem Fehler eine Stunde Pause
    assert factsx.redispatch_tage(date(2026, 2, 20)) == w and factsx.SRC["Netzeingriffe je Tag (netztransparenz)"]["ok"] is False


def test_unfertige_netzeingriffe_werden_genannt_und_nachgeholt(ablage, monkeypatch):
    netz = {"runter": 1.0, "oeko": 1.0, "reihe": [i / 50 for i in range(200)] + [1.0], "vorlaeufig": True}
    assert "vollständige Meldung der Netzeingriffe" in bericht.baue(tage(GUT), netz=netz)["fehlt"]
    assert not any("Netzeingriffe" in x for x in bericht.baue(tage(GUT), netz={**netz, "vorlaeufig": False})["fehlt"])
    # Der Tag davor wird noch einmal geprüft und ergänzt
    menge = {}
    monkeypatch.setattr(bericht, "rechne", lambda tag=None: bericht.baue(tage(GUT, tag=tag or heute), netz={**netz, "runter": menge.get(tag, 1.0)}))
    monkeypatch.setattr(requests, "post", lambda *a, **k: Antwort({"zeiten": []}))
    heute = TAG
    bericht.schritt()
    heute = TAG + timedelta(days=1)
    menge[TAG] = 6.0
    bericht.schritt()
    assert "Leitungen waren überlastet" in text(bericht.lade("2026-12-24")) and bericht.vorhanden() == ["2026-12-24", "2026-12-25"]


def test_datencheck_prueft_die_netzeingriffe(monkeypatch):
    import datencheck

    def befunde(tage_):
        monkeypatch.setattr(factsx, "rd_datei", lambda: {"2026-12": {"t": 1, "tage": tage_}} if tage_ else {})
        c = datencheck.Check(date(2026, 12, 24))
        c.redispatch()
        return [(f["id"].split(":")[0], f["level"]) for f in c.findings]
    assert befunde({}) == [] and befunde({"2026-12-22": [2, 1]}) == []
    assert befunde({"2026-12-10": [2, 1]}) == [("luecke", "gelb")] and befunde({"2026-12-22": [2, 3]}) == [("grenze", "rot")]


def test_datencheck_prueft_die_tagespreise(monkeypatch):
    import datencheck
    tag = date(2026, 12, 24)
    gut = {(tag - timedelta(days=i)).isoformat(): 8.0 for i in range(1, 370)}

    def befunde(p, soll=8.1):
        monkeypatch.setattr(bericht, "smard_datei", lambda: {"t": 1, "preis": p})
        c = datencheck.Check(tag)
        c.agg = lambda *a: soll
        c.day_prices()
        return [(f["id"].split(":")[0], f["level"]) for f in c.findings]
    assert befunde(gut) == [] and befunde({}) == []
    assert befunde(gut, 80.0) == [("vergleich", "gelb")]
    assert befunde({k: v for i, (k, v) in enumerate(gut.items()) if i > 9}) == [("luecke", "gelb")]
    assert ("grenze", "rot") in befunde({**gut, "2026-06-01": 820.0})


def test_kalender_passt_zum_urteil():
    alle = tage(GUT)
    jahr = bericht.urteil(alle)["jahr"]
    assert jahr[-1][2] == bericht.urteil(alle)["stufe"]
    assert all(70 <= sum(x[2] == s for x in jahr) <= 76 for s in range(5))


# ------------------------------------------------------------------ Seite
def seite(code):
    js = (ROOT / "web/static/bericht.js").read_text(encoding="utf-8")
    kopf = ("global.window=global;global.innerWidth=1200;global.document={querySelector:()=>null,querySelectorAll:()=>[],addEventListener:()=>{}};"
            "global.requestAnimationFrame=()=>0;global.setInterval=()=>0;\n")
    p = subprocess.run(["node", "-"], input=kopf + js + "\nconst T=window.BERICHT;" + code, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


@braucht_node
@pytest.mark.parametrize("werte", [GUT, SCHLECHT, {"wind": 0.0, "sonne": 0.0, "fossil": 80, "co2": 900, "preis": -3}])
def test_jede_grafik_zeichnet_sauber(werte):
    t = energy.local_day("2026-12-24")[1]
    voll = highlights.alle(tage(werte), stundenmix(wind=werte["wind"] * 1000), preis(werte["preis"], negativ=2), last(), {"saldo": 12, "land": [("fr", 15), ("ch", -3)]},
                           {"runter": 9, "oeko": 5, "reihe": [i / 50 for i in range(200)] + [9]},
                           {"min": (t + 6 * 3600, 49.8), "max": (t, 50.02), "verlauf": [[t, 50.0], [t + 6 * 3600, 49.8], [t + 23 * 3600, 50.01]]})
    y = lambda n, d: highlights._hl("vergleich", "T", 1, 1, ["x"], kopf="K", einheit="GW", balken=[[f"Land {i}", 10 * i, "abd"[i % 3]] for i in range(n)])
    voll += [y(2, 0), y(3, 0), y(9, 0), highlights._hl("tage", "T", 1, 1, ["x"], werte=[[x["d"].isoformat(), x["ws"]] for x in tage(werte)[-21:]], mittel=30.1, n=3)]
    b, leer = bericht.baue(tage(werte)), bericht.baue(tage(werte, n=50))
    b["szenen"] = [b["szenen"][0], b["szenen"][-1], *voll]
    out = seite("const o=[];for(const b of %s)for(const z of b.szenen)o.push([z.art,T.G[z.art](z)]);o.push(['figur',T.figur('x')]);console.log(JSON.stringify(o))"
                % json.dumps([b, leer]))
    assert {"nachbarn", "preis", "netz", "frequenz", "start", "fazit"} <= {a for a, _ in out} and ({"mehrwind"} if werte["wind"] < 5 else {"wind"}) <= {a for a, _ in out}
    for art, s in out:
        assert s.startswith("<svg") and not re.search(r"NaN|undefined|Infinity|var\(|color-mix|null", s), art


@braucht_node
def test_szenen_folgen_dem_ton():
    r = seite("""const b={dauer:10,zeiten:[[0,1],[1.3,3],[4,6],[6.3,9]],szenen:[{saetze:[1,2]},{saetze:[3,4]}]},p=T.plan(b);
        console.log(JSON.stringify([p,[0,1.25,3.5,4,9.9].map(t=>T.szeneBei(p,T.satzBei(b,t))),
          ["2026-12-24","2026-12-23","2026-12-20"].map(d=>T.vorTagen(d,new Date("2026-12-24T23:30:00Z")))]))""")
    assert [(x["ab"], x["bis"], x["erster"]) for x in r[0]] == [(0, 4, 0), (4, 10, 2)]
    assert r[1] == [0, 0, 0, 1, 1]
    v = seite("""const b={tag:"2026-12-24",mp3:null};console.log(JSON.stringify([[{tag:"2026-12-25",mp3:null},true],[{tag:"2026-12-24",mp3:"x"},false],
        [{tag:"2026-12-24",mp3:"x"},true],[{tag:"2026-12-24",mp3:null},false]].map(([k,m])=>T.veraltet(b,k,m))))""")
    assert v == [True, True, False, False]                                 # neuer Tag immer, neuer Ton nur vor dem Abspielen
    assert r[2] == ["gestern", "vorgestern", "vor 5 Tagen"]                # Ortszeit: in Berlin ist schon der 25.


def test_eigener_menuepunkt_statt_startseite():
    """Nutzerwunsch 25.12.: Volt steht nicht auf der Startseite, sondern hat wie „Energie“ einen eigenen Menüpunkt."""
    html = (ROOT / "web/static/index.html").read_text(encoding="utf-8")
    for x in ('id="v-bericht"', "bericht.js?v=", "bericht.css?v=", 'bericht:"Tagesbericht"'):
        assert x in html, x
    menue = html[html.index("<nav>"):html.index("</nav>")]
    assert menue.count('data-v="bericht"') == 1
    assert html.count("Tagesbericht") == 1 and "box-bericht" not in html   # nur der Seitentitel, keine Kachel


def ablauf_js(lauf, antwort):
    """bericht.js mit einer Attrappe der Seite laufen lassen; api(u) antwortet mit antwort (JS-Ausdruck, u = Adresse)."""
    js = (ROOT / "web/static/bericht.js").read_text(encoding="utf-8")
    b = {**bericht.baue(tage(GUT), stundenmix(), preis(2.3), last()), "dauer": 99, "zurueck": None}
    b["zeiten"] = [[i, i + 1] for i in range(sum(len(z["saetze"]) for z in b["szenen"]))]
    kopf = """global.window=global;global.innerWidth=1200;const takte=[];global.setInterval=f=>takte.push(f);global.requestAnimationFrame=()=>1;
        const hoert={},geholt=[],knopf={},stumm={dataset:{},style:{},clientWidth:900,hidden:false,classList:{toggle(){}},setAttribute(){},removeAttribute(){},querySelectorAll:()=>[]};
        const el=s=>s==".brplay"?knopf:stumm;stumm.querySelector=el;
        stumm.querySelectorAll=s=>s==".brfig [data-r]"?["kopf","korper","mund","licht","blick","augL","augR","braL","braR","armL","armR","unterL","unterR"].map(r=>({...stumm,dataset:{r}})):[];
        global.Audio=class{constructor(){this.currentTime=0;this.an=false;global.ton=this}getAttribute(){return this.src}play(){this.an=true;return Promise.resolve()}pause(){this.an=false}};
        global.document={hidden:false,querySelector:el,querySelectorAll:()=>[],addEventListener:(n,f)=>{hoert[n]=f}};
        const ruhe=(ms=5)=>new Promise(r=>setTimeout(r,ms)),seite=v=>hoert["kp:render"]({detail:{view:v}});
        const B0=%s;global.api=async u=>{geholt.push(u);return (%s)};\n""" % (json.dumps(b), antwort)
    p = subprocess.run(["node", "-"], input=kopf + js + "\n(async()=>{" + lauf + "})()", capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


@braucht_node
@pytest.mark.parametrize("vor,abrufe", [('"2026-12-25"', ["bericht", "bericht"]), ("null", ["bericht", "bericht/kurz"])])
def test_wiederkommen_zeigt_den_neuesten_tag(vor, abrufe):
    """Wer zuletzt einen älteren Tag aufgeblättert hatte, bekommt beim nächsten Öffnen wieder den neuesten."""
    assert ablauf_js('renderBericht();await ruhe();seite("home");renderBericht();await ruhe();console.log(JSON.stringify(geholt))',
                     "{...B0,mp3:null,vor:%s}" % vor) == abrufe


@braucht_node
def test_verlassen_haelt_den_ton_an_und_verwirft_spaete_antworten():
    assert ablauf_js('renderBericht();await ruhe();knopf.onclick();const an=ton.an;seite("home");console.log(JSON.stringify([an,ton.an]))',
                     '{...B0,mp3:"x.mp3",vor:null}') == [True, False]
    assert ablauf_js('renderBericht();seite("home");await ruhe(60);renderBericht();await ruhe(60);console.log(JSON.stringify(geholt))',
                     '(await ruhe(30),{...B0,mp3:null,vor:null})') == ["bericht", "bericht"]


@braucht_node
def test_seite_ohne_bericht_versucht_es_wieder():
    assert ablauf_js('renderBericht();await ruhe();takte.forEach(f=>f());await ruhe();takte.forEach(f=>f());await ruhe();console.log(JSON.stringify(geholt))',
                     '(()=>{if(geholt.length==1)throw new Error("404");return {...B0,mp3:null,vor:null}})()') == ["bericht", "bericht", "bericht/kurz"]


# --------------------------------------------------------------------------- Neue Wünsche vom 26.12.: SMARD direkt, Regionen, ältere Tage
def smard_zip(tag, **aendern):
    """Antwort des SMARD-Abrufs wie im Original: Semikolon, deutsches Zahlenformat, MWh je Viertelstunde, "-" für fehlend."""
    import io
    import zipfile
    import smard
    n = round(24 * 4 * 1) if tag.month != 10 else 100
    werte = {k: "250,5" for k in smard.ERZEUGUNG} | {"Kernenergie": "-", "Photovoltaik": "1.000,0", "Netzlast": "12.500,0", "Deutschland/Luxemburg": "80,0",
                                                      "Nettoexport": "-500,0", "Frankreich (Export)": "100,0", "Frankreich (Import)": "-700,0",
                                                      "Polen (Export)": "200,0", "Polen (Import)": "-100,0"} | aendern
    zeilen = ["\ufeffDatum von;Datum bis;" + ";".join(f"{k} [MWh] Originalauflösungen" for k in werte)]
    for i in range(n):
        zeilen.append("x;y;" + ";".join(w[i] if isinstance(w, list) else w for w in werte.values()))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("a.csv", "\n".join(zeilen))
    return b.getvalue()


def test_smard_tag_einheiten():
    import smard
    r = smard.lies(smard_zip(TAG), TAG)
    assert r["last"]["mittel"] == 50 and len(r["last"]["stunden"]) == 24                       # 12.500 MWh je Viertelstunde = 50 GW
    assert r["preis"] == {"mittel": 8, "stunden": r["preis"]["stunden"], "negativ": 0}         # 80 €/MWh = 8 ct/kWh
    assert len(r["mix"]) == 24 and r["mix"][0]["mw"]["Wind"] == 2 * 1002 and r["mix"][0]["mw"]["Solar"] == 4000
    n = r["nachbar"]
    assert n["saldo"] == 2 and n["land"] == [("fr", pytest.approx(2.4)), ("pl", pytest.approx(-.4))]
    assert n["importwert"] == pytest.approx(48e6 * .08) and n["draufgezahlt"] == 0             # 2 GW x 24 h = 48 Mio. kWh
    umstellung = date(2026, 10, 25)
    assert len(smard.lies(smard_zip(umstellung), umstellung)["mix"]) == 25                     # Zeitumstellung


def test_smard_tag_negativpreis_und_luecken():
    import smard
    r = smard.lies(smard_zip(TAG, **{"Deutschland/Luxemburg": ["-50,0"] * 8 + ["100,0"] * 88, "Nettoexport": "500,0",
                                     "Frankreich (Export)": "500,0", "Frankreich (Import)": "0,0", "Polen (Export)": "0,0", "Polen (Import)": "0,0"}), TAG)
    assert r["preis"]["negativ"] == 2 and r["nachbar"]["draufgezahlt"] == pytest.approx(2e6 * 2 * .05)
    assert r["nachbar"]["importwert"] == pytest.approx(-2e6 * 22 * .1 + 2e6 * 2 * .05)
    assert smard.lies(smard_zip(TAG, Photovoltaik="-"), TAG)["mix"] is None                    # Solarstrom noch nicht gemeldet
    assert smard.lies(smard_zip(TAG, Photovoltaik=["1.000,0"] * 50 + ["-"] * 46), TAG)["mix"] is None      # halber Tag darf nicht als wenig Sonne zählen
    r = smard.lies(smard_zip(TAG, Erdgas=["1,0"] * 95 + ["-"], Netzlast=["1,0"] * 95 + ["-"]), TAG)
    assert r["mix"] is None and r["last"] is None and r["preis"]
    assert smard.lies(smard_zip(TAG, **{"Polen (Export)": "-", "Nettoexport": "-700,0"}), TAG)["nachbar"]["saldo"] == pytest.approx(2.8)
    assert smard.lies(smard_zip(TAG, **{"Polen (Import)": "-900,0"}), TAG)["nachbar"] is None  # Länder und Saldo passen nicht zusammen


def test_smard_ausfall_nimmt_den_speicher(monkeypatch):
    import smard
    monkeypatch.setattr(smard, "tag", lambda d: (_ for _ in ()).throw(requests.ConnectionError("weg")))
    monkeypatch.setattr(smard, "regionen", lambda d, w: None)
    speicher(monkeypatch, lambda d: range(24), "SMARD")
    monkeypatch.setattr(bericht, "tageswerte", lambda tag=None: tage(GUT))
    monkeypatch.setattr(energy, "mix", lambda t: {"hours": stundenmix(), "source": "SMARD (Bundesnetzagentur)"})
    for n, w in (("preis_tag", preis(2.3)), ("last_tag", last()), ("nachbarn", None), ("netz_tag", None), ("frequenz_tag", None), ("wind_nebenan", None)):
        monkeypatch.setattr(bericht, n, lambda *a, w=w: w)
    stand = []
    b = bericht.rechne(TAG, lambda p, t: stand.append(p))
    assert b["werte"]["preis"] == 2.3 and "Börsenpreis" not in b["fehlt"] and "Nachbarländer" in b["fehlt"]
    assert stand == sorted(stand) and stand[-1] < 60 and factsx.SRC["Tagesdaten (SMARD)"]["ok"] is False
    monkeypatch.setattr(bericht, "tageswerte", lambda tag=None: tage(GUT)[:-1])
    assert bericht.rechne(TAG) is None


def test_stundenmix_nur_mit_vollem_solarstrom(monkeypatch):
    monkeypatch.setattr(energy, "mix", lambda t: {"hours": stundenmix(), "source": "Energy-Charts (Fraunhofer ISE)"})
    speicher(monkeypatch, lambda d: range(24))
    assert len(bericht.stunden_mix_tag(TAG)) == 24
    speicher(monkeypatch, lambda d: range(12))
    assert bericht.stunden_mix_tag(TAG) == []


def test_smard_tag_ersetzt_fehlenden_tag(monkeypatch):
    """Der Speicher hat den Tag noch nicht (Energy-Charts gestört): Dann kommt alles von SMARD."""
    import smard
    monkeypatch.setattr(smard, "tag", lambda d: smard.lies(smard_zip(TAG), TAG))
    monkeypatch.setattr(smard, "regionen", lambda d, w: None)
    monkeypatch.setattr(bericht, "tageswerte", lambda tag=None: tage(GUT)[:-1])
    for n in ("netz_tag", "frequenz_tag", "wind_nebenan"):
        monkeypatch.setattr(bericht, n, lambda *a: None)
    b = bericht.rechne(TAG)
    assert b["tag"] == "2026-12-24" and b["werte"] == {"wind": 2.0, "sonne": 4.0, "fossil": 3.0, "preis": 8}
    assert not {"Strommix je Stunde", "Verbrauch", "Börsenpreis", "Nachbarländer"} & set(b["fehlt"])


def speicher(monkeypatch, solar, quelle="Energy-Charts"):
    """Speicher mit den Solarstunden solar(tag) -> Stunden (Ortszeit), dazu Wind rund um die Uhr."""
    name = "smard_gen_solar" if quelle == "SMARD" else "energy_charts_power_solar"

    def vm_range(q, a, b, st):
        assert name.rsplit("_", 1)[0] in q
        tag = datetime.fromtimestamp(a, energy.TZ).date()
        return [{"metric": {"__name__": n}, "values": [[a + h * 3600, "4"] for h in std]} for n, std in ((name, solar(tag)), (name.rsplit("_", 1)[0] + "_wind_onshore", range(24)))]
    monkeypatch.setattr(energy, "vm_range", vm_range)


@pytest.mark.parametrize("quelle", ["SMARD", "Energy-Charts"])
def test_solar_voll(monkeypatch, quelle):
    voll = lambda d, std: speicher(monkeypatch, lambda t: std, quelle) or bericht.solar_voll(d, quelle)
    juni = date(2026, 6, 21)
    assert voll(TAG, range(24)) and voll(TAG, range(8, 16)) and voll(juni, range(5, 21))        # nachts darf der Wert fehlen
    assert not voll(TAG, range(13)) and not voll(TAG, []) and not voll(juni, range(5, 17)) and not voll(TAG, range(11, 24))
    assert not voll(TAG, [h for h in range(24) if h != 12])


def test_nur_vollstaendig_gemeldete_tage(monkeypatch):
    import smard
    vor = TAG - timedelta(days=1)
    mix = {}                                                                 # was SMARD je Tag direkt liefert

    def tag(d):
        if mix.get(d) is None:
            raise requests.ConnectionError("weg")
        return smard.lies(mix[d], d)
    monkeypatch.setattr(smard, "tag", tag)
    monkeypatch.setattr(smard, "regionen", lambda d, w: None)
    lager = [{**x, "quelle": "Energy-Charts"} for x in tage(GUT, n=370)]
    monkeypatch.setattr(bericht, "tageswerte", lambda tag=None: [dict(x) for x in lager if not tag or x["d"] <= tag])
    for n in ("netz_tag", "frequenz_tag", "wind_nebenan", "nachbarn", "preis_tag", "last_tag"):
        monkeypatch.setattr(bericht, n, lambda *a: None)
    monkeypatch.setattr(energy, "mix", lambda t: {"hours": [], "source": ""})
    speicher(monkeypatch, lambda d: range(24))
    assert bericht.rechne(TAG)["werte"]["sonne"] == 18.9                    # SMARD weg, Speicher vollständig
    speicher(monkeypatch, lambda d: range(12) if d == TAG else range(24))
    assert bericht.rechne(TAG) is None and bericht.rechne()["tag"] == vor.isoformat()          # halber Tag: der davor zählt
    mix[TAG] = smard_zip(TAG, Photovoltaik=["9,0"] * 50 + ["-"] * 46)
    assert bericht.rechne(TAG) is None                                       # SMARD antwortet, ist aber auch noch nicht fertig
    mix[vor] = smard_zip(vor)
    r = bericht.rechne()
    assert r["tag"] == vor.isoformat() and r["werte"]["sonne"] == 4 and r["vergleichstage"] == 365      # Zahlen von SMARD, nicht aus dem Speicher
    mix.clear()
    speicher(monkeypatch, lambda d: [])
    assert bericht.rechne() is None
    monkeypatch.setattr(energy, "vm_range", lambda *a: (_ for _ in ()).throw(requests.ConnectionError("VM weg")))
    assert bericht.rechne(TAG) is None                                       # nicht prüfbar zählt nicht als vollständig
    lager[-1]["quelle"] = "SMARD Tageswerte"
    assert bericht.rechne(TAG)["werte"]["sonne"] == 18.9                    # amtliche Tagessumme


def test_netzeingriffe_aelterer_tage_mit_ganzem_vergleichsjahr(monkeypatch):
    datei, holt = {}, []

    def redispatch(d):
        holt.append(d)
        fehlt = [k for k in (f"{y}-{m:02d}" for y in (2025, 2024) for m in range(12, 0, -1)) if k not in datei and "2024-06" <= k <= "2025-06"]
        for k in fehlt[-3:]:
            datei[k] = {"t": 0, "tage": {f"{k}-{t:02d}": [1.0, 1.0] for t in range(1, 29)}}
        return {t: v for x in datei.values() for t, v in x["tage"].items()}
    monkeypatch.setattr(factsx, "redispatch_tage", redispatch)
    monkeypatch.setattr(factsx, "rd_datei", lambda: datei)
    r = bericht.netz_tag(date(2025, 6, 15))
    assert len(holt) == 5 and len(datei) == 13 and len(r["reihe"]) > 330
    del datei["2024-08"], datei["2024-09"]
    monkeypatch.setattr(factsx, "redispatch_tage", lambda d: {"2025-06-15": [1, 1]})
    assert bericht.netz_tag(date(2025, 6, 15)) is None                       # Quelle gestört: lieber fehlend als falscher Vergleich


def test_viel_blaettern_laesst_dem_juengsten_tag_den_ton(archiv, ablage):
    for i in range(1, bericht.KEEP + 4):
        bericht._bauen(bericht.baue(tage(GUT, tag=TAG - timedelta(days=i + 5))))
        bericht._aufraeumen()
    assert bericht.bericht()["mp3"] and len(list(ablage.glob("*.mp3"))) <= bericht.KEEP


def test_dauerhaft_fehlende_quelle_wird_nur_taeglich_geprueft(archiv, monkeypatch):
    alt = (TAG - timedelta(days=50)).isoformat()
    bericht.bericht(alt)
    bis_fertig(alt)
    jetzt = time.time()
    for tage_spaeter, erwartet in ((.5, 1), (1.1, 2), (1.5, 2), (2.2, 3)):
        monkeypatch.setattr(time, "time", lambda t=jetzt + tage_spaeter * 86400: t)
        if "arbeit" in bericht.bericht(alt):
            bis_fertig(alt)
        assert len(archiv) == erwartet


def test_tag_ohne_solarstrom_ist_nicht_fertig(monkeypatch):
    zeile = lambda d, sonne: (d, 0, 0, "Test", {"Wind": 480000, "Solar": sonne, "Gas": 240000}, None)
    monkeypatch.setattr(energy, "mix_daily", lambda: [zeile(TAG - timedelta(days=1), 24000), zeile(TAG, 0)])
    monkeypatch.setattr(bericht, "smard_preise", lambda: {})
    t = bericht.tageswerte()
    assert [x["d"] for x in t] == [TAG - timedelta(days=1)]
    assert t[0]["wind"] == 20 and t[0]["ws_pct"] == pytest.approx(100 * 21 / 31) and t[0]["fossil_pct"] == pytest.approx(100 * 10 / 31)


def test_urteil_nach_anteil_nicht_nach_menge():
    """Feiertag: gleicher Anteil bei kleinerem Verbrauch darf das Urteil nicht ändern."""
    halb = {"wind": 15, "sonne": 5, "fossil": 12, "co2": 300, "preis": 9}
    gross = {**halb, "ws_pct": 60, "fossil_pct": 30}
    klein = {**{k: v / 2 for k, v in halb.items()}, "preis": 9, "ws_pct": 60, "fossil_pct": 30}
    assert bericht.urteil(tage(gross))["platz"] == bericht.urteil(tage(klein))["platz"]


def test_vergleich_mit_der_jahreszeit():
    def satz(pct, winter=40):
        t = tage({**GUT, "ws_pct": pct})
        for x in t[:-1]:
            x["ws_pct"] = (winter if x["d"].month in (11, 12, 1, 2) else 60) + (x["d"].toordinal() * 7) % 21 - 10
        return text(bericht.baue(t))
    assert "Für die Jahreszeit war das normal." in satz(42)
    assert "Für die Jahreszeit war das viel." in satz(50)
    assert "Für die Jahreszeit war das" not in satz(31)                      # selten im ganzen Jahr: Dann steht das da


REGION = [("Osten", 40.0), ("Ostsee", 70.0), ("Nordsee", 147.0), ("Nord–Bayern", 94.0), ("Westen", 144.0), ("Südwesten", 251.0)]


def test_wind_in_brandenburg():
    r = lambda land, f: [(h["titel"], h["richtung"], " ".join(h["saetze"])) for h in highlights.regional({"land": land, "wind": 1.5, "faktor": f})]
    titel, richtung, t = r(REGION, 4.9)[0]
    assert (titel, richtung) == ("Flaute bei dir im Osten", -1)
    assert "nur 40 Prozent des üblichen Windstroms, in Baden-Württemberg dagegen 251." in t and "mindestens 4-mal so viele Windräder gebraucht" in t
    assert "Windräder" not in r(REGION, 2.0)[0][2] and "Windräder" not in r(REGION, None)[0][2]
    assert "nicht einmal hundertmal" in r(REGION, 400)[0][2]
    stark = [("Osten", 293.0)] + [(n, 60.0 if n == "Nordsee" else 140.0) for n, _ in REGION[1:]]
    assert r(stark, .5)[0][:2] == ("Viel Wind bei dir im Osten", 1) and "auf der Nordsee nur 60" in r(stark, .5)[0][2]
    assert r([(n, 20.0) for n, _ in REGION], 11)[0][0] == "Kaum Wind bei dir im Osten"
    assert r([(n, 100.0) for n, _ in REGION], 1.5) == [] and r([(n, 40.0) for n, _ in REGION], 3.5) == []       # nichts sticht heraus


def test_region_im_bericht_nach_dem_gesamtbild():
    b = bericht.baue(tage({**SCHLECHT, "wind": 12}), region={"land": REGION, "wind": 1.5, "faktor": 4.9})
    assert "region" in b["themen"] and "Wind je Region" not in b["fehlt"] and b["szenen"][0]["art"] == "start"
    json.dumps(b, allow_nan=False)


def test_regionen_anteil_faktor_und_unvollstaendige_tage(monkeypatch):
    import smard
    w = {k: {(TAG - timedelta(days=i)).isoformat(): 4.0 for i in range(1, 400)} | {TAG.isoformat(): 1.0} for _, k in smard.GEBIET}
    w |= {"50Hertz last": {TAG.isoformat(): 10.0}, "50Hertz pv": {TAG.isoformat(): 1.0}, "50Hertz bio": {TAG.isoformat(): 1.5}, "50Hertz wasser": {TAG.isoformat(): .5}}
    monkeypatch.setattr(smard, "zonen", lambda d: w)
    r = smard.regionen(TAG, 6.1)
    assert r == {"land": [(n, 25.0) for n, _ in smard.GEBIET], "wind": 1.0, "faktor": 6.0}      # (10 - 1 - 1 - 1,5 - 0,5) / 1
    assert smard.regionen(TAG, 9) is None                                    # Gebiete passen nicht zu ganz Deutschland
    assert smard.regionen(TAG + timedelta(days=1)) is None
    del w["Amprion on"][TAG.isoformat()]
    assert smard.regionen(TAG) is None


def test_zonen_ausfall_behaelt_den_alten_stand(tmp_path, monkeypatch):
    import smard
    monkeypatch.setattr(smard, "ZONEN_DATEI", str(tmp_path / "z.json"))
    monkeypatch.setattr(smard.zonen, "fehler", 0)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    ms = energy.local_day(date.today().isoformat())[1] * 1000
    monkeypatch.setattr(requests.Session, "get", lambda self, u, timeout: Antwort({"timestamps": [1], "series": [[ms, smard._stunden(date.today()) * 2000], [ms + 864e5, None]]}))
    w = smard.zonen(date.today())
    assert w["50Hertz on"] == {date.today().isoformat(): 2.0} and len(w) == 10                 # MWh am Tag -> GW im Schnitt
    monkeypatch.setattr(requests.Session, "get", lambda self, u, timeout: (_ for _ in ()).throw(requests.ConnectionError("weg")))
    assert smard.zonen(date.today()) == w                                    # frisch: kein Abruf
    monkeypatch.setattr(time, "time", lambda t=time.time(): t + 7 * 3600)
    assert smard.zonen(date.today()) == w and smard.zonen.fehler > 0


def bis_fertig(tag):
    for _ in range(300):
        s = bericht.stand(tag)
        if s["fertig"]:
            return s
        time.sleep(.01)
    raise AssertionError("wird nicht fertig")


@pytest.fixture
def archiv(ablage, monkeypatch):
    """Jüngster Tag liegt fertig da, ältere entstehen auf Abruf."""
    gebaut = []

    def rechne(tag=None, fort=lambda p, t: None):
        gebaut.append(tag and tag.isoformat())
        fort(30, "Daten")
        return None if tag == TAG - timedelta(days=9) else bericht.baue(tage(GUT, tag=tag or TAG))
    monkeypatch.setattr(bericht, "rechne", rechne)
    monkeypatch.setattr(bericht, "_STAND", {})
    monkeypatch.setattr(bericht, "_WUNSCH", [])
    monkeypatch.setattr(requests, "get", lambda *a, **k: Antwort({"fertig": 3}))
    monkeypatch.setattr(requests, "post", sprecher)
    bericht.schritt()
    gebaut.clear()
    return gebaut


def test_aelterer_tag_auf_abruf(archiv, ablage, monkeypatch):
    alt = (TAG - timedelta(days=100)).isoformat()
    r = bericht.bericht(alt)
    assert set(r["arbeit"]) >= {"prozent", "text", "fertig"} and "szenen" not in r and r["tag"] == alt and r["zurueck"] and r["vor"]
    assert bis_fertig(alt)["prozent"] == 100
    r = bericht.bericht(alt)
    assert r["mp3"] and r["szenen"] and r["letzter"] == "2026-12-24" and archiv == [alt]
    assert bericht.bericht()["tag"] == "2026-12-24"                          # „gestern“ bleibt der Standard
    # neue Regeln: beim nächsten Aufschlagen neu gerechnet, der jüngste bleibt bis dahin sichtbar
    monkeypatch.setattr(bericht, "_STAND", {})
    monkeypatch.setattr(bericht, "VERSION", 99)
    assert bericht.bericht()["tag"] == "2026-12-24"
    assert bericht.bericht(alt)["arbeit"] and bis_fertig(alt)
    assert archiv == [alt, alt] and bericht.lade(alt)["version"] == 99
    # Ton aufgeräumt: nur neu sprechen, nicht neu rechnen
    b = bericht.lade(alt)
    bericht._ablage(alt, {**b, "fehlt": []})
    next(ablage.glob(alt + "-*.mp3")).unlink()
    monkeypatch.setattr(bericht, "_STAND", {})
    assert bericht.bericht(alt)["arbeit"] and bis_fertig(alt) and bericht.bericht(alt)["mp3"] and len(archiv) == 2


def test_aelterer_tag_ohne_stimme_oder_ohne_daten(archiv, monkeypatch):
    monkeypatch.setattr(requests, "post", lambda *a, **k: Antwort({"zeiten": []}))
    alt, leer = (TAG - timedelta(days=3)).isoformat(), (TAG - timedelta(days=9)).isoformat()
    bericht.bericht(alt)
    bis_fertig(alt)
    r = bericht.bericht(alt)
    assert r["szenen"] and r["mp3"] is None and len(archiv) == 1             # stumm zeigen statt endlos neu zu versuchen
    bericht.bericht(leer)
    bis_fertig(leer)
    assert bericht.bericht(leer)["arbeit"] == {**bericht.stand(leer), "fertig": True} and "reichen die Daten nicht" in bericht.stand(leer)["text"]
    assert len(archiv) == 2
    for falsch in ("2026-12-25", (TAG - timedelta(days=366)).isoformat(), "kein-datum"):
        with pytest.raises(HTTPException):
            bericht.bericht(falsch)


def test_schnelles_blaettern_rechnet_nur_den_letzten(archiv):
    t = [(TAG - timedelta(days=i)).isoformat() for i in range(20, 25)]
    with bericht._ARBEIT:                                                    # Volt ist gerade beschäftigt
        for x in t:
            assert "anderen Tag" in bericht.bericht(x)["arbeit"]["text"]
        time.sleep(.05)
        assert archiv == []
    bis_fertig(t[-1])
    assert archiv == [t[-1]] and bericht.stand(t[0])["fertig"]


def test_fortschritt_der_stimme(monkeypatch):
    monkeypatch.setattr(requests, "get", lambda *a, **k: Antwort({"fertig": 2}))
    monkeypatch.setattr(requests, "post", lambda *a, **k: time.sleep(.9) or sprecher(*a, **k))
    b, log = bericht.baue(tage(GUT)), []
    assert bericht.vertone(b, lambda p, t: log.append((p, t)))[0]
    n = len(bericht.saetze(b))
    assert log[0] == (60, "Text einsprechen") and log[1] == (60 + 38 * 2 / n, f"Text einsprechen, Satz 3 von {n}")


@braucht_node
def test_fortschritt_auf_der_seite():
    """Älterer Tag: Balken zeigen, nachfragen, bis er fertig ist, dann den Bericht laden. Wer die Seite verlässt, beendet das Nachfragen."""
    antwort = """u.startsWith("bericht/stand")?{prozent:n<2?40:100,text:"x",fertig:n++>=2}:u.includes("tag=")?(n>2?{...B0,vor:"2026-12-24"}:{tag:"2026-12-01",arbeit:{prozent:5,text:"x",fertig:false}}):B0"""
    lauf = """global.n=0;const alt=setTimeout;global.setTimeout=(f,ms)=>alt(f,ms==1000?5:ms);renderBericht();await ruhe();stumm.value="2026-12-01";stumm.min="2026-01-01";stumm.max="2026-12-24";
        stumm.onchange();await ruhe(150);const a=geholt.slice();global.n=-1e6;stumm.onchange();await ruhe(30);seite("start");await ruhe(20);const m=geholt.length;await ruhe(60);console.log(JSON.stringify([a,geholt.length-m]))"""
    geholt, danach = ablauf_js(lauf, antwort)
    assert geholt == ["bericht", "bericht?tag=2026-12-01"] + ["bericht/stand?tag=2026-12-01"] * 3 + ["bericht?tag=2026-12-01"] and danach == 0
