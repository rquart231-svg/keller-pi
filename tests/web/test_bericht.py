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
                    "ws_pct": 100 * (wind + sonne) / 60, "co2": 600 - 500 * q, "preis": 20 - 18 * q})
    return out + [{"d": tag, "erz": 60.0, "ws": letzter["wind"] + letzter["sonne"],
                   "ws_pct": 100 * (letzter["wind"] + letzter["sonne"]) / 60, **letzter}]


GUT = {"wind": 39.5, "sonne": 18.9, "fossil": 6.0, "co2": 110.0, "preis": 2.3}
SCHLECHT = {"wind": 2.2, "sonne": 1.1, "fossil": 44.5, "co2": 590.0, "preis": 19.8}


def stundenmix(tag=TAG):
    t = energy.local_day(tag.isoformat())[1]
    return [{"t": t + h * 3600, "mw": {"Wind": 20000, "Solar": 5000, "Gas": 9000 + (3000 if h == 1 else 0), "Braunkohle": 8000, "Biomasse": 4000}} for h in range(24)]


def preis(w, tag=TAG, negativ=0):
    t = energy.local_day(tag.isoformat())[1]
    return {"mittel": w, "stunden": [(t + h * 3600, w + (5 if h == 17 else 0)) for h in range(24)], "negativ": negativ}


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
    assert "der beste von 366 Tagen" in text(bericht.baue(tage(alle), [], None, None, None))
    keiner = {"wind": 0, "sonne": 0, "fossil": 80, "co2": 900, "preis": 90}
    u = bericht.urteil(tage(keiner))
    assert (u["platz"], u["punkte"], u["stufe"]) == (366, 0, 0)


def test_fuenf_gleich_grosse_gruppen():
    alle = tage(GUT)
    stufen = [bericht.urteil(alle[:-1] + [{**x, "d": TAG}])["stufe"] for x in alle[:-1:5]]
    assert all(12 <= stufen.count(s) <= 17 for s in range(5)), [stufen.count(s) for s in range(5)]


def test_zu_wenige_tage_oder_fehlender_preis():
    b = bericht.baue(tage(GUT, n=100), [], None, None, None)
    assert b["wort"] is None and "fehlen mir noch Vergleichstage" in text(b) and "von 100 Tagen" not in text(b)
    ohne = tage({**GUT, "preis": None})
    u = bericht.urteil(ohne)
    assert set(u["noten"]) == {"ws", "fossil"} and u["wort"] == "sehr gut"
    b = bericht.baue(ohne, [], None, None, None)
    assert "Der Strompreis fehlt in diesem Urteil" in text(b)
    b = bericht.baue([{**x, "preis": None} for x in ohne[:-1]] + [{**ohne[-1], "preis": 8.2}], stundenmix(), preis(8.2), 50, None)
    assert "Der Strompreis fehlt in diesem Urteil" in text(b) and "Preisvergleich mit dem Jahr" in b["fehlt"]
    b = bericht.baue(ohne, [], None, None, None)
    assert "Börse" not in text(b) and {"Börsenpreis", "Nachbarländer", "Stundenwerte"} == set(b["fehlt"])


def test_text_nennt_gruende_und_zahlen():
    b = bericht.baue(tage(SCHLECHT), stundenmix(), preis(19.8), 57.0, {"saldo": 6.2, "land": [("ch", 4.0), ("fr", 2.5), ("pl", -.3)]})
    t = text(b)
    assert "ein sehr schlechter Tag" in t and "2,2 Gigawatt" in t and "Es war also Flaute" in t
    assert "Schlecht war: wenig Strom aus Wind und Sonne, viel Kohle und Gas und ein hoher Preis." in t
    assert "um 1 Uhr, mit 20 Gigawatt" in t and "um 17 Uhr mit 24,8 Cent" in t
    assert "am meisten aus der Schweiz" in t and "6,2 Gigawatt dazu" in t
    assert [z["art"] for z in b["szenen"]] == ["start", "wind", "sonne", "mix", "nachbarn", "preis", "fazit"]
    assert "GWh" not in t and "nan" not in t.lower() and "None" not in t and "gestern" not in t
    json.dumps(b, allow_nan=False)


def test_export_ausgleich_und_negative_preise():
    n = lambda s, l: text(bericht.baue(tage(GUT), [], preis(2.3, negativ=3), 50, {"saldo": s, "land": l}))
    assert "gingen 8,0 Gigawatt ins Ausland, am meisten in die Niederlande" in n(-8, [("fr", -1), ("nl", -7)])
    assert "fast ausgeglichen" in n(.2, [("fr", .2)])
    assert "Rund 3 Stunden lang lag der Preis unter null" in n(0, [("fr", 0)])


def test_viel_wind_und_trotzdem_viel_kohle():
    t = text(bericht.baue(tage({**GUT, "fossil": 40}), [], None, None, None))
    assert "Trotzdem liefen viele Kohle- und Gaskraftwerke" in t and "Lücke" not in t


def test_alle_formulierungen_ohne_ausreisser():
    """Ein Jahr lang jeden Tag bauen: keine leeren oder kaputten Sätze, höchstens rund zwei Minuten."""
    for k in range(0, 365, 9):
        d = TAG + timedelta(days=k)
        w = GUT if k % 2 else SCHLECHT
        b = bericht.baue(tage(w, tag=d), stundenmix(d), preis(w["preis"], d), 50, {"saldo": 3, "land": [("dk", 3)]})
        for s in bericht.saetze(b):
            assert s["text"].strip() == s["text"] and s["text"][-1] in ".!?:" and "  " not in s["text"], s
            assert not re.search(r"\bden \d|CO₂|−|„|\b1 Uhr", s["text"]), s
        assert bericht.stumm(bericht.saetze(b))["dauer"] < 150


def test_aussprache():
    g = bericht.gesprochen
    assert g("Wir schauen auf Donnerstag, den 24. Dezember.") == "Wir schauen auf Donnerstag, den vierundzwanzigsten Dezember."
    assert g("Freitag, den 1. Mai") == "Freitag, den ersten Mai" and g("den 31. Januar") == "den einunddreißigsten Januar"
    assert g("um 1 Uhr, um 21 Uhr") == "um ein Uhr, um 21 Uhr" and "C O zwei" in g("168 Gramm CO₂")
    for x in ("im Schnitt 18,1 Cent je", "im Schnitt 5,1 Gigawatt", "mit 21,1 Gigawatt", "mit 11 Gigawatt"):
        assert g(x) == x
    assert g("im Schnitt 1 Gigawatt") == "im Schnitt ein Gigawatt" and len(bericht.ORD) == 32


def test_tageslaenge_bei_zeitumstellung(monkeypatch):
    assert (bericht.stunden(date(2026, 3, 29)), bericht.stunden(date(2026, 10, 25)), bericht.stunden(TAG)) == (23, 25, 24)
    x = lambda q: [(date(2026, 3, 29), 50, 60, q, {"Wind": 230000, "Gas": 230000}, None)]
    monkeypatch.setattr(bericht, "smard_preise", dict)
    monkeypatch.setattr(energy, "mix_daily", lambda: x("SMARD Tageswerte"))
    assert bericht.tageswerte()[0]["wind"] == pytest.approx(10)            # 230 GWh in 23 h
    monkeypatch.setattr(energy, "mix_daily", lambda: x("Energy-Charts"))
    assert bericht.tageswerte()[0]["wind"] == pytest.approx(230 / 24)      # aus Stundenmitteln mal 24 gerechnet


def test_vergleich_nur_mit_den_365_tagen_davor(monkeypatch):
    monkeypatch.setattr(bericht, "smard_preise", lambda: {"2026-12-24": 8.2})
    monkeypatch.setattr(energy, "mix_daily", lambda: [(TAG - timedelta(days=i), 50, 60, "SMARD", {"Wind": 24000 * (i + 1)}, None) for i in range(800, -1, -1)])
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


def test_smard_einheiten_und_ausfall(ablage, monkeypatch):
    ms = energy.local_day("2026-12-24")[1] * 1000

    def get(url, **k):
        if "index" in url:
            return Antwort({"timestamps": [1, 2]})
        return Antwort({"series": [[ms, 82.0 if "/4169/" in url else 999.0], [ms + 864e5, None]]})
    monkeypatch.setattr(requests, "get", get)
    r = bericht.smard_preise()
    assert r == {"2026-12-24": 8.2}                                         # €/MWh -> ct/kWh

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
    b = bericht.baue(tage(GUT), stundenmix(), preis(2.3), 50, None)
    monkeypatch.setattr(bericht, "rechne", lambda: json.loads(json.dumps(b)))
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
    assert r["mp3"] is None and len(r["zeiten"]) == len(bericht.saetze(b)) and r["dauer"] > 30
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


def test_alte_berichte_werden_geloescht_und_blaettern(ablage, monkeypatch):
    monkeypatch.setattr(requests, "post", lambda *a, **k: Antwort({"zeiten": []}))
    for i in range(bericht.KEEP + 3):
        d = TAG + timedelta(days=i)
        monkeypatch.setattr(bericht, "rechne", lambda d=d: bericht.baue(tage(GUT, tag=d), [], None, None, None))
        bericht.schritt()
    alle = bericht.vorhanden()
    assert len(alle) == bericht.KEEP and alle[-1] == (TAG + timedelta(days=bericht.KEEP + 2)).isoformat()
    r = bericht.bericht(alle[3])
    assert (r["zurueck"], r["vor"]) == (alle[2], alle[4]) and bericht.bericht()["vor"] is None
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
    b = bericht.baue(tage(werte), stundenmix(), preis(werte["preis"], negativ=2), 57, {"saldo": -2, "land": [("fr", 1), ("ch", -3)]})
    leer = bericht.baue(tage(werte, n=50), [], None, None, None)
    out = seite("const o=[];for(const b of %s)for(const z of b.szenen)o.push([z.art,T.G[z.art](z)]);o.push(['figur',T.figur('x')]);console.log(JSON.stringify(o))"
                % json.dumps([b, leer]))
    assert len(out) == 7 + 5 + 1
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


@braucht_node
@pytest.mark.parametrize("vor,abrufe", [("2026-12-24", ["bericht", "bericht"]), (None, ["bericht", "bericht/kurz"])])
def test_wiederkommen_zeigt_den_neuesten_tag(vor, abrufe):
    """Wer zuletzt einen älteren Tag aufgeblättert hatte, bekommt beim nächsten Öffnen wieder den neuesten."""
    b = {**bericht.baue(tage(GUT), stundenmix(), preis(2.3), 57, None), "mp3": None, "dauer": 9, "zurueck": None, "vor": vor}
    b["zeiten"] = [[i, i + 1] for i in range(sum(len(z["saetze"]) for z in b["szenen"]))]
    js = (ROOT / "web/static/bericht.js").read_text(encoding="utf-8")
    kopf = """global.window=global;global.innerWidth=1200;global.setInterval=()=>1;global.requestAnimationFrame=()=>1;global.cancelAnimationFrame=()=>0;
        const hoert={},geholt=[],el=()=>({dataset:{},style:{},hidden:false,classList:{toggle(){},add(){},remove(){}},setAttribute(){},removeAttribute(){},
          querySelector:el,querySelectorAll:()=>[]});
        global.document={hidden:false,querySelector:el,querySelectorAll:()=>[],addEventListener:(n,f)=>{hoert[n]=f}};
        const antwort=%s;global.api=async u=>{geholt.push(u);return antwort};\n""" % json.dumps(b)
    lauf = """\n(async()=>{const ruhe=()=>new Promise(r=>setTimeout(r,5));renderBericht();await ruhe();hoert["kp:render"]({detail:{view:"home"}});
        renderBericht();await ruhe();console.log(JSON.stringify(geholt))})()"""
    p = subprocess.run(["node", "-"], input=kopf + js + lauf, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == abrufe
