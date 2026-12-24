"""Energie-Seite (web/static/netz.js): Anzeige-Regeln des Nutzers."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

JS = (Path(__file__).resolve().parents[2] / "web" / "static" / "netz.js").read_text(encoding="utf-8")


def line(name):
    m = re.search(rf"^const {name}=.*$", JS, re.M)
    assert m, name
    return m.group(0)


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_kleine_leistung_in_watt():
    code = line("f") + "\n" + line("kw") + "\nconsole.log(JSON.stringify([0,40,44,-160,994,995,1500,12345].map(kw)))"
    out = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert out == ["0 W", "40 W", "40 W", "160 W", "990 W", "1,0 kW", "1,5 kW", "12,3 kW"]


def test_oben_steht_der_bruttopreis():
    top = JS[JS.index("function topBar"):JS.index("function ticker")]
    assert "Strom brutto" in top and "D.price.now.dyn" in top


def test_keine_gigawattstunden_bei_import():
    imp = JS[JS.index('if(k=="imp")'):JS.index('if(k=="price")')]
    assert "GWh" not in imp and "gwh(" not in imp


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_sonne_heute_morgens_nicht_null():
    # 9-10 Uhr steigt die Leistung von 0 auf 0,2 kW (10-min-Werte): Zähler zeigt noch 0,0, Fläche ~0,1 kWh
    curve = [[9 * 3600 + i * 600, 0.2 * i / 6] for i in range(7)]
    code = "\n".join([line("areaKwh"), line("pvToday"),
                      f"const c={json.dumps(curve)};console.log(JSON.stringify([pvToday(0,c),pvToday(0.3,c),pvToday(5.2,c),pvToday(null,[]),pvToday(0,[])]))"])
    out = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert abs(out[0] - 0.1) < 0.01          # Fläche statt 0,0
    assert out[1] == 0.3                      # Zähler größer: Zähler bleibt
    assert out[2] == 5.2                      # ab 1 kWh immer der Zähler
    assert out[3] is None and out[4] == 0


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_sonne_text_liest_die_kurve_der_seite():
    # gleiche Datenform wie api/series (D.hs = {series: {pv: [[t, W], ...]}})
    pts = [[9 * 3600 + i * 600, 200 * i / 6] for i in range(7)]
    code = "\n".join([line("f"), line("kwh"), line("areaKwh"), line("pvToday"), line("pvKwhTxt").replace("const pvKwhTxt", "var pvKwhTxt"),
                      f"var D={{hs:{{series:{{pv:{json.dumps(pts)}}}}}}};console.log(JSON.stringify([pvKwhTxt(0),(D={{}},pvKwhTxt(0)),pvKwhTxt(2.4)]))"])
    out = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert out == ["0,10 kWh", "0,00 kWh", "2,4 kWh"]


def test_jeder_wechselnde_block_hat_pause():
    # Nutzer 22.12.: Bühne, Info-Kachel und Laufschrift einzeln anhalten
    page = JS[JS.index("window.renderNetz"):JS.index("// Uhr, Laufschrift")]
    top = JS[JS.index("function topBar"):JS.index("function ticker")]
    assert 'pbtn("data-ltpause"' in page and 'pbtn("data-ltpausei"' in page and 'pbtn("data-ltpauset"' in top
    for fn in ("togglePause", "togglePauseI", "togglePauseT"):
        assert f"function {fn}()" in JS
    assert "if(tick%2==0&&!S.pausedT)" in JS


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_pause_laeuft_an_derselben_stelle_weiter():
    # Pause merkt sich die Restzeit, Weiter startet den Zeitgeber mit genau dieser Restzeit
    arm = JS[JS.index("function armInfo("):JS.index("function bindMap")]
    tog = JS[JS.index("function togglePauseI("):JS.index("function togglePauseT(")]
    code = f"""
let now=1000;Date.now=()=>now;const timers=[];global.setTimeout=(f,ms)=>{{timers.push(ms);return timers.length}};global.clearTimeout=()=>{{}};
const S={{pausedI:false}},INFO_MS=13000,view="netz",document={{hidden:false}};let bar=[];
const q=()=>null,setBtn=()=>{{}},freezeBar=()=>bar.push("frei"),resumeBar=(s,ms)=>bar.push(ms),showInfo=()=>{{}};
{arm}
{tog}
armInfo();now+=5000;togglePauseI();now+=60000;togglePauseI();
console.log(JSON.stringify({{timers,bar,left:S.inLeft}}))"""
    out = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert out["timers"] == [13000, 8000]   # nach 5 s Pause: noch 8 s, egal wie lange angehalten
    assert out["bar"] == ["frei", 8000]


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_pause_bleibt_beim_neuaufbau_an_ihrer_stelle():
    # Zweitprüfung: renderNetz (neue Daten, Tab zurück) darf eine Pause nicht auf 0 zurücksetzen
    rb = JS[JS.index("function restartBar("):JS.index("/* ---------- Gedankenexperiment")]
    code = f"""
const S={{paused:true,stLeft:4000,keep:false}};const el={{id:"ltstp",style:{{}},offsetWidth:1}};
{rb}
S.keep=true;restartBar(el,16000);const a=[el.style.width,S.stLeft];
S.keep=false;restartBar(el,16000);console.log(JSON.stringify([a,[el.style.width,S.stLeft]]))"""
    out = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert out[0] == ["75%", 4000]       # Neuaufbau: 12 von 16 s waren gelaufen, Restzeit bleibt
    assert out[1] == ["0", 16000]        # Ansicht von Hand gewechselt: von vorn


def test_angehaltene_laufschrift_bleibt_beim_neuaufbau():
    top = JS[JS.index("function topBar"):JS.index("function ticker")]
    assert "S.pausedT&&S.tkTxt" in top


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_installiert_im_jahresmittel():
    # Ø installiert = Mittel aus Vorjahresende und Jahresende; erstes Jahr ohne Vorjahr: Jahresende
    fn = JS[JS.index("function capAvg("):JS.index("function einspRows(")]
    code = fn + '\nconst C=[{year:2024,wind:72,solar:99},{year:2025,wind:78,solar:116}];console.log(JSON.stringify([capAvg(C,2025,"wind"),capAvg(C,2025,"solar"),capAvg(C,2024,"wind"),capAvg(C,2026,"wind")]))'
    out = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert out == [75, 107.5, 72, None]


def test_wind_und_solar_getrennt_im_jahresverlauf():
    fc = JS[JS.index("function factsChart"):JS.index("function priceWhy")]
    assert "y.wind" in fc and "y.solar" in fc and ">Wind</span>" in fc and ">Solar</span>" in fc
