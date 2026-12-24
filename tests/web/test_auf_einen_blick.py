"""„Energiewende auf einen Blick“ und die aufgeräumten Ansichten der Energie-Seite (Nutzerwunsch 24.12.2026)."""
import json
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_energiewende_zahlen import seite  # noqa: E402

import fakten  # noqa: E402

EW = fakten.EW
braucht_node = pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
SETZE = "D.fakt={ew:%s,items:[]};" % json.dumps(EW, ensure_ascii=False)


def test_urteil_passt_zu_den_zahlen():
    """Wer die Zahlen nachträgt und ein Urteil kippt, muss die Kachel umsortieren."""
    assert EW["co2"][max(EW["co2"])] < 0.6 * EW["co2"][1990]
    assert EW["oeko"][max(EW["oeko"])] > 50                                       # „Mehr als die Hälfte“
    assert EW["ausfall"][max(EW["ausfall"])] <= EW["ausfall"][min(EW["ausfall"])]
    tempo = lambda z: z["zubau"] / z["monate"] * 12 / z["noetig"]
    assert tempo(EW["solar"]) > 0.85 and tempo(EW["wind"]) < 0.7
    preis = dict(EW["preis"]["werte"])
    assert EW["preis"]["werte"][0][0] == "Deutschland" and preis["Deutschland"] > 1.15 * preis["EU-Schnitt"]
    assert EW["netz"]["betrieb"] + EW["netz"]["fertig"] < 0.5 * EW["netz"]["gesamt"]
    assert sum(v for _, v in EW["sektor"]["werte"]) > 0
    assert EW["primaer"][max(EW["primaer"])] < 0.5 * EW["oeko"][max(EW["oeko"])]


def test_jede_zahl_hat_quelle_und_pruefdatum():
    items = {f[0]: f for f in fakten.FAKTEN}
    for k in ("co2", "oeko", "ausfall", "primaer", "solar", "wind", "noetig", "netz", "preis", "sektor"):
        f = items["ew_" + k]
        assert f[5].startswith("https://") and date.fromisoformat(f[6]) <= date.fromisoformat(f[7])
    assert len(items) == len(fakten.FAKTEN)
    antwort = json.loads(json.dumps(fakten.fakten(), ensure_ascii=False))
    assert antwort["ew"]["co2"]["1990"] == 367


@braucht_node
def test_beide_ansichten_zeigen_die_zahlen():
    gut, schlecht, leer = seite("const l=T.ewScene('gut');" + SETZE +
                                "const g=T.ewScene('gut'),s=T.ewScene('schlecht');console.log(JSON.stringify([tx(g),tx(s),tx(l)]))")
    assert "−58 %" in gut and "58,6 %" in gut and "11,7 Minuten" in gut and "134 von 215 GW" in gut and "16,2 GW" in gut
    assert "36,2 ct/kWh" in schlecht and "18 % in Betrieb" in schlecht and "12.031 km" in schlecht
    assert "72,5 von 115 GW" in schlecht and "+5,5 Mio. t Treibhausgase" in schlecht and "22,4 %" in schlecht
    assert "geladen" in leer
    for t in (gut, schlecht):
        assert "NaN" not in t and "undefined" not in t and "GWh" not in t


@braucht_node
def test_grafik_ohne_farben_die_der_fernseher_nicht_kann():
    s = seite(SETZE + "console.log(JSON.stringify(T.ewScene('gut')+T.ewScene('schlecht')))")
    assert "var(" not in s and "color-mix" not in s


@braucht_node
def test_wechsel_laeuft_im_kreis_und_unteransichten_fuehren_zurueck():
    r = seite("""const n=T.STAGE_N,w=T.STAGE.findIndex(x=>x.wwi),seen=[];let i=0;for(let k=0;k<n;k++){seen.push(i);i=T.stageNav(i).next}
        const subs=T.STAGE.map((x,j)=>x.sub?T.stageNav(j):null).filter(Boolean);
        console.log(JSON.stringify({n,alle:T.STAGE.length,infos:T.INFO.length,ende:i,seen,w,subs,first:T.stageNav(0).prev,order:T.STAGE.findIndex(x=>x.sub)}))""")
    assert r["n"] + r["infos"] <= 24
    assert r["ende"] == 0 and r["seen"] == list(range(r["n"])) and r["first"] == r["n"] - 1
    assert r["order"] == r["n"] and len(r["subs"]) == 2                       # Unteransichten stehen hinten
    assert all(x["prev"] == r["w"] and x["next"] == (r["w"] + 1) % r["n"] for x in r["subs"])


@braucht_node
def test_keine_ansicht_stuerzt_ohne_daten_ab():
    out = seite("""D.price=D.flows=D.mix=D.live=null;const o={};for(const [k,t] of T.INFO){o[k]=[typeof t=="function"?t():t,T.infoHtml(k)]}
        console.log(JSON.stringify(o))""")
    for k, (titel, html) in out.items():
        assert titel and html, k
        assert "undefined" not in html and "NaN" not in html, k


@braucht_node
def test_titel_folgt_dem_preis():
    t = seite("""const r=[];for(const p of [-2,3,9,22]){lage({Gas:8000},60000,0,p);r.push(T.INFO.find(x=>x[0]=="warum")[1]())}console.log(JSON.stringify(r))""")
    assert t[0] == t[1] == "Warum ist Strom so billig?" and t[3] == "Warum ist Strom so teuer?" and t[2].startswith("Wer macht")


@braucht_node
def test_gasfarbe_vergleicht_mit_dem_vorjahr():
    r = seite("""const g=(a,b)=>{D.gas={latest:{full:a,twh:90,trend:-.3,day:"2027-03-20"},last_year:{full:b,day:"2026-03-20"},series:[],source:"GIE"};D.lng={latest:{day:"2027-03-20"},avg30_gwh:253};return T.infoHtml("gas")};
        console.log(JSON.stringify([g(33,34),g(33,60)]))""")
    assert "#3ecf8e" in r[0] and "#ff6159" in r[1]                              # 33 % im März ist normal, 27 Punkte weniger nicht
    assert "≈ 11 %" in r[0]


@braucht_node
def test_kosten_stehen_auch_ohne_netzbetreiber_daten():
    t = seite("D.eingr={error:1};console.log(JSON.stringify(tx(T.infoHtml('eingr'))))")
    assert "198 € je Einwohner" in t and "37 € je Einwohner" in t


@braucht_node
def test_strom_im_haus_kostet_die_mischung():
    r = seite("""global.CFG={tariff:{fixed:{ct_kwh:28}},feed_in:{ct_kwh:8}};
        console.log(JSON.stringify([T.kwhCost({flow:{pv:500,load:1000,battery:0,grid:500}}).now,T.kwhCost({flow:{pv:0,load:1000,battery:0,grid:1000}}).now,T.kwhCost(null)]))""")
    assert r == [18, 28, None]


def test_fester_gasverbrauch_steht_in_der_faktenliste():
    js = (Path(fakten.__file__).parent / "static" / "netz.js").read_text(encoding="utf-8")
    wert = {f[0]: f[2] for f in fakten.FAKTEN}["gas_tag"]
    assert f"const GAS_TAG={wert};" in js and wert == round(864e3 / 365)


@braucht_node
def test_solar_nicht_rot_wenn_das_tempo_fast_reicht():
    """Kachel „Solar wächst schnell“ und „Schaffen wir das Ziel 2030?“ dürfen sich nicht widersprechen."""
    code = """D.stor={build:{solar:[[2024,101.7,88],[2025,118.1,108],[2026,134.3,128],[2030,null,215]],won:[[2024,63.5,69],[2025,68.1,76],[2026,72.4,84],[2030,null,115]],
        woff:[[2025,9.7,12],[2026,11.7,14],[2030,null,30]]}};console.log(JSON.stringify(tx(T.ausbauInfo())))"""
    for tag in ("2026-12-24", "2027-01-31"):                 # auch wenn der erste Wert des neuen Jahres noch fehlt
        solar, wind = seite(code, tag + "T12:00:00+01:00").split("Wind an Land")
        assert "knapp zu langsam" in solar and "Tempo zu langsam" in wind
