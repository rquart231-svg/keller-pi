"""Befunde der großen Datenprüfung vom 24.12.2026: Preise, Stundenwerte, Tageswerte, Quellen-Ausfall, Aussagen auf der Seite."""
import json
import math
import os
import shutil
import subprocess
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parents[2]
VM = os.environ.get("TEST_VM_URL")
braucht_vm = pytest.mark.skipif(not VM, reason="TEST_VM_URL nicht gesetzt")
braucht_node = pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")


class Antwort:
    def __init__(self, j):
        self.j = j

    def raise_for_status(self):
        pass

    def json(self):
        return self.j


def mitternacht(d):
    from energy import TZ
    return int(datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp())


# ------------------------------------------------------------------ echter Speicher
def schreibe(rows):
    """rows: (quelle, metrik, wert, t, einheit), genau wie der Sammler."""
    import tsdb
    w = tsdb.Writer()
    w.url = VM + "/write"
    for r in rows:
        w.add_market(*r)
    assert w.flush()
    for x in ("force_flush", "resetRollupResultCache"):
        requests.post(f"{VM}/internal/{x}", timeout=30).raise_for_status()


@braucht_vm
def test_boersenpreis_sitzt_auf_seiner_viertelstunde():
    import energy
    import plan
    y = datetime.now(energy.TZ).date() - timedelta(days=1)
    s = mitternacht(y)
    n = (mitternacht(y + timedelta(days=1)) - s) // 900
    schreibe([("energy_charts", "price_day_ahead", i, s + i * 900, "ct/kWh") for i in range(-8, n + 8)])
    soll = [float(i) for i in range(n)]
    assert [x["spot"] for x in energy.prices(y.isoformat())["slots"]] == soll
    for k in (40, 60, n):               # VictoriaMetrics rundet erst ab 50 Punkten
        assert plan._vm_chunk(s, s + k * 900) == {s + i * 900: float(i) for i in range(k)}


@braucht_vm
def test_stundenwerte_ohne_versatz():
    import energy
    import grid
    import netzplus
    y = datetime.now(energy.TZ).date() - timedelta(days=8)       # eigener Tag, damit sich die Tests nicht stören
    s = mitternacht(y)
    sol = lambda i: max(0.0, 45000 * math.sin(math.pi * (i / 4 - 5) / 16)) if 20 < i < 84 else 0.0
    schreibe([z for i in range(-4, 96) for z in (("energy_charts", "power_solar", sol(i), s + i * 900, "MW"),
                                                 ("energy_charts", "power_wind_onshore", 10000, s + i * 900, "MW"),
                                                 ("cbpf", "flow_fr", i, s + i * 900, "MW"))])
    std = lambda h: sum(sol(4 * h + k) for k in range(4)) / 4
    m = {(x["t"] - s) / 3600: x["mw"]["Solar"] for x in energy.mix(y.isoformat())["hours"]}
    assert all(abs(m[h] - std(h)) <= 1 for h in range(23))
    grid._CACHE.clear()
    fl = {(x["t"] - s) / 3600: x["fr"] for x in grid.flows(y.isoformat(), y.isoformat())["hours"]}
    assert fl[12] in (49, 50) and fl[0] in (1, 2)
    p = {(h - s) / 3600: a for h, _, a in netzplus._fc_day(y.isoformat(), s, {"solar": [[s + i * 900, sol(i)] for i in range(96)]})["solar"]["hours"]}
    assert all(abs(p[h] - std(h)) <= 1 for h in range(23))


@braucht_vm
def test_halber_tag_wird_nicht_hochgerechnet(monkeypatch):
    import energy
    monkeypatch.setattr(energy, "ARCHIVE", "gibt/es/nicht")
    heute = datetime.now(energy.TZ).date()
    d1, d2, d3 = (heute - timedelta(days=k) for k in (1, 2, 3))
    ec = {"wind_onshore": 20000, "solar": 5000, "fossil_brown_coal_lignite": 9000, "fossil_hard_coal": 3000, "fossil_gas": 6000, "biomass": 4000}
    sm = {"wind_onshore": 2000, "solar": 100, "lignite": 9000, "hard_coal": 3000, "gas": 6000, "biomass": 4000}
    rows = []
    for d in (d1, d2, d3):
        for i in range(96):
            t = mitternacht(d) + i * 900
            if d != d3:                                      # vor 3 Tagen fehlt Energy-Charts ganz
                rows += [("energy_charts", "power_" + k, v, t, "MW") for k, v in ec.items()]
            if d == d2 or i < 32:                            # SMARD: gestern und vor 3 Tagen nur bis 8 Uhr
                rows += [("smard", "gen_" + k, v, t, "MW") for k, v in sm.items() if not (d == d2 and k == "lignite")]
    schreibe(rows)
    energy._DAILY["days"] = None
    try:
        got = {x[0]: x for x in energy.mix_daily()}
    finally:
        energy._DAILY["days"] = None
    assert got[d1][3] == "Energy-Charts" and got[d1][1] == pytest.approx(53.2, abs=0.1)      # 25/47 GW
    assert got[d2][3] == "Energy-Charts"                     # SMARD ohne Braunkohle zählt nicht
    assert d3 not in got                                     # lieber Lücke als falscher Flautentag


# ------------------------------------------------------------------ ohne Speicher
def test_negative_stunden_bei_wechselnder_schrittweite(monkeypatch):
    import grid
    from energy import TZ
    ts, pr, t = [], [], int(datetime(2025, 1, 1, tzinfo=TZ).timestamp())
    wechsel, ende = (int(datetime(*x, tzinfo=TZ).timestamp()) for x in ((2025, 10, 1), (2026, 1, 1)))
    while t < ende:
        x = datetime.fromtimestamp(t, TZ)
        ts.append(t)
        pr.append(-5 if x.day == 1 and 10 <= x.hour < 14 else 250 if x.day == 2 and x.hour in (17, 18) else 80)
        t += 3600 if t < wechsel else 900
    monkeypatch.setattr(grid.requests, "get", lambda *a, **k: Antwort({"unix_seconds": ts, "price": pr}))
    grid._FACTS["neg"].clear()
    r = grid._neg_hours(2025)
    grid._FACTS["neg"].clear()
    assert r["neg"] == [4] * 12 and r["high"] == [2] * 12
    assert r["hours"][9] == 745 and sum(r["hours"]) == 8760


def test_umlagen_gelten_ab_stichtag():
    import energy
    vor, ab = (energy.dyn_parts(mitternacht(d)) for d in (date(2026, 12, 31), date(2027, 1, 1)))
    assert vor["umlagen"] == 2.946 and ab["umlagen"] == 3.621 and "ab" not in ab
    assert vor["netzentgelt"] == ab["netzentgelt"] == 5.47
    diff = energy.dyn_end(10, mitternacht(date(2027, 1, 1))) - energy.dyn_end(10, mitternacht(date(2026, 12, 31)))
    assert diff == pytest.approx(0.675 * 1.19)
    assert energy.cfg()["tariff"]["dynamic"]["umlagen"] == 2.946       # Vorlage bleibt unverändert


@braucht_node
def test_browser_rechnet_mit_denselben_stichtagen():
    import app
    import energy
    d = app.config()["tariff"]["dynamic"]
    html = (ROOT / "web/static/index.html").read_text(encoding="utf-8")
    fn = "\n".join(z for z in html.splitlines() if z.startswith(("function dynAt(", "function dynEnd(")))
    ts = [mitternacht(date(2027, 1, 1)) - 1, mitternacht(date(2027, 1, 1))]
    r = subprocess.run(["node", "-e", f"const CFG={{tariff:{{dynamic:{json.dumps(d)}}}}};{fn};console.log(JSON.stringify({ts}.map(t=>dynEnd(10,t))))"],
                       capture_output=True, text=True, check=True)
    assert json.loads(r.stdout) == pytest.approx([energy.dyn_end(10, t) for t in ts])


def test_ein_fehlversuch_nach_24_h_ist_noch_kein_ausfall():
    """Quelle mit einem Abruf am Tag: last_ok ist beim naechsten Abruf immer 24 h alt."""
    import factsx
    try:
        factsx.mark("Testquelle", True)
        factsx.SRC["Testquelle"]["last_ok"] -= 86400
        factsx.mark("Testquelle", False, RuntimeError("weg"))
        x = next(x for x in factsx.health()["sources"] if x["name"] == "Testquelle")
        assert x["age_h"] == 24 and x["fail_h"] == 0 and x["fails"] == 1
        factsx.mark("Testquelle", True)
        assert factsx.SRC["Testquelle"]["fail_since"] is None
    finally:
        factsx.SRC.pop("Testquelle", None)


def test_pumpspeicher_verduennen_co2_nicht():
    import energy
    assert energy.co2_g_kwh({"Gas": 20, "Pumpspeicher": 100}) == pytest.approx(394)
    assert energy.co2_g_kwh({"Pumpspeicher": 100}) is None


def test_ausfall_bleibt_sichtbar_bis_zum_naechsten_echten_abruf():
    import factsx
    c, lage = {"t": 0, "res": None, "ttl": 3600}, {"ok": True}

    def abruf():
        if c["res"] and time.time() - c["t"] < c["ttl"]:
            return c["res"]
        if not lage["ok"]:
            raise RuntimeError("weg")
        c.update(t=time.time(), res={"x": 1})
        return c["res"]
    f = factsx.guarded("Testquelle", c)(abruf)
    try:
        assert "stale" not in f()
        gut = factsx.SRC["Testquelle"]["last_ok"]
        lage["ok"], c["t"] = False, 0
        assert f()["stale"]
        for _ in range(3):                                   # weitere Seitenaufrufe aus dem Zwischenspeicher
            assert f()["stale"]
        assert factsx.SRC["Testquelle"]["ok"] is False and factsx.SRC["Testquelle"]["last_ok"] == gut
        lage["ok"], c["t"] = True, 0
        assert "stale" not in f() and factsx.SRC["Testquelle"]["ok"] is True
    finally:
        factsx.SRC.pop("Testquelle", None)


def test_gasspeicher_ohne_wert_ist_nicht_null_prozent(monkeypatch):
    import factsx
    rows = [{"gasDayStart": "2026-12-22", "full": "60.1", "gasInStorage": "150", "trend": "-0.4"},
            {"gasDayStart": "2026-12-23", "full": "-", "gasInStorage": "-", "trend": "-"}]
    monkeypatch.setattr(factsx.requests, "get", lambda *a, **k: Antwort({"data": rows, "last_page": 1}))
    monkeypatch.setitem(factsx._GAS, "res", None)
    assert factsx._gas()["latest"]["full"] == 60.1
    factsx._GAS["res"] = None
    factsx.SRC.pop("Gasspeicher (AGSI+)", None)


def test_laendervergleich_kennt_fehlende_tage(monkeypatch):
    import energy
    monkeypatch.setattr(energy, "eu_days", lambda a, b: {("lu", date(2026, 12, 1)): {"Pumpspeicher": 500}})
    monkeypatch.setattr(energy, "mix_daily", lambda: [(date(2026, 12, 1), 0, 0, "x", {"Gas": 1}, None)])
    rows = energy.mix_eu("2026-12-01", "2026-12-30")["rows"]
    assert [r["cc"] for r in rows] == ["de"] and rows[0]["complete"] is False       # nur Pumpspeicher: Land auslassen
    assert energy.mix_eu("2026-12-01", "2026-12-01")["rows"][0]["complete"] is True


# ------------------------------------------------------------------ Seite
KOPF = """
const fs=require("fs");let src=fs.readFileSync(process.argv[1],"utf8");
const jetzt=new Date(process.argv[2]).getTime(),Echt=Date;
global.Date=class extends Echt{constructor(...a){a.length?super(...a):super(jetzt)}static now(){return jetzt}};
global.window={addEventListener(){},matchMedia:()=>({matches:false})};global.innerWidth=1900;global.innerHeight=1000;
global.document={querySelector:()=>null,querySelectorAll:()=>[],addEventListener(){},documentElement:{classList:{remove(){},add(){}}}};
global.setInterval=()=>0;global.localStorage={getItem:()=>null};
src=src.replace(/\\n\\}\\)\\(\\);\\s*$/,"\\nglobal.T={D,wwiScene,noFossil,storInfo,priceWhy,ausbauInfo,infoHtml,countryCard,negInfo,factsChart,eingrInfo,euInfo,kpis,ewScene,STAGE,STAGE_N,INFO,stageNav,kwhCost};\\n})();");
eval(src);const {D}=T,tx=s=>s.replace(/<svg.*?<\\/svg>/gs,"").replace(/<[^>]+>/g," ").replace(/\\s+/g," ");
const now=Date.now()/1000,H=Math.floor(now/3600)*3600;
const lage=(mw,load,imp,p)=>{D.mix={now:{t:H-3600,mw},hours:[]};D.live={load,freq:[]};D.flows={now:{t:H,flows:{fr:imp},sum:imp},countries:[]};D.price={fixed:27.88,now:{spot:p,dyn:22},slots:[]}};
"""


def seite(code, jetzt="2026-12-24T12:00:00+01:00"):
    r = subprocess.run(["node", "-e", KOPF + code, str(ROOT / "web/static/netz.js"), jetzt], capture_output=True, text=True,
                       env={**os.environ, "TZ": "Europe/Berlin"})
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@braucht_node
def test_gas_setzt_den_preis_nur_bei_passendem_preis():
    a, b = seite("""const mw={Wind:15000,Solar:0,Gas:8000,Braunkohle:9000,Steinkohle:3000};
        lage(mw,60000,0,3);const a=tx(T.priceWhy());lage(mw,60000,4000,14);console.log(JSON.stringify([a,tx(T.priceWhy())]))""")
    assert "setzt den Preis aber kaum" in a and "Wahrscheinlich setzen Gaskraftwerke" in b
    assert "günstiger als eigene" not in b


@braucht_node
def test_faktencheck_nimmt_im_januar_das_letzte_volle_jahr():
    j = """D.facts={years:[{year:2015,days:365,wind:14,solar:7,coal:44,nuclear:15,g_kwh:480},{year:2026,days:365,wind:32,solar:19,coal:20,nuclear:0,g_kwh:300},
        {year:2027,days:25,wind:40,solar:3,coal:28,nuclear:0,g_kwh:400}]};console.log(JSON.stringify(tx(T.factsChart())))"""
    t = seite(j, "2027-01-26T12:00:00+01:00")
    assert "Solar 7 % → 19 %" in t and "→ 3 %" not in t and "Jahr läuft noch" in t


@braucht_node
def test_ausbautempo_kippt_nicht_zum_jahreswechsel():
    b = """D.stor={build:{solar:[[2025,118,108],[2026,136,128],[2027,137.2,150],[2030,null,215]],won:[],woff:[]}};
        try{console.log(JSON.stringify(tx(T.ausbauInfo())))}catch(e){console.log(JSON.stringify("Fehler "+e))}"""
    t = seite(b, "2027-01-15T12:00:00+01:00")
    assert "vor dem Plan" in t and "Zubau 2026: +18,0 GW" in t and "2027 bisher: +1,2 GW" in t and "ab jetzt nötig 19,6 GW/Jahr" in t


@braucht_node
def test_speicher_hoechstens_ihre_leistung_und_nicht_doppelt():
    t, r = seite("""D.stor={years:[{year:2026,gw:17,gwh:25}]};D.pump={cap_gwh:40};
        lage({Wind:5000,Gas:9000,Braunkohle:12000,Steinkohle:4000,Pumpspeicher:5500},50000,0,14);
        console.log(JSON.stringify([tx(T.storInfo()),T.noFossil()]))""")
    assert "34 % für 1,5 h" in t and "Minuten" not in t
    assert r["cover"] == pytest.approx(1.0 + 6.8) and r["now"] == pytest.approx(25 - 7.8)
    assert r["hours"] == pytest.approx(10 / 6.8)


@braucht_node
def test_netzeingriffe_ohne_prognosemengen():
    t = seite("""D.eingr={months:[{month:"2026-11",rd_down_ee:720,rd_down_conv:100,rd_down_other:0,rd_up:360,curtail:5000,partial:false}]};
        console.log(JSON.stringify(tx(T.eingrInfo())))""")
    assert "Ø 1,0 GW" in t and "Ø 0,5 GW" in t and "GWh" not in t and "206 Tsd." in t


@braucht_node
def test_eu_schnitt_ist_kein_land_und_saldo_stimmt():
    t, c = seite("""const z=(cc,g)=>({cc,name:cc,g_kwh:g,ws:1,nuclear:1,complete:true});D.eu={rows:[z("fr",30),z("eu",200),z("de",300),z("pl",600)]};
        D.flows={span_h:15,countries:[{cc:"at",imp:300,exp:24300,net:-24000,own:{}}],now:{flows:{at:-1000}}};
        console.log(JSON.stringify([tx(T.euInfo()),tx(T.countryCard("at"))]))""")
    assert "Platz 2 von 3" in t and "EU gesamt: 200 g" in t
    assert "Export Ø 1,6 GW" in c


@braucht_node
def test_guenstigste_stunden_nennen_den_tag():
    t = seite("""const h0=new Date();h0.setHours(0,0,0,0);const s=h0/1000,sl=(o,f)=>Array.from({length:96},(_,i)=>({t:s+o+i*900,spot:f(Math.floor(i/4))}));
        D.price={slots:sl(0,h=>h<3?1:15)};D.priceTom={slots:sl(86400,h=>h>=13&&h<16?5:16)};console.log(JSON.stringify(tx(T.infoHtml("price"))))""")
    assert "morgen 13:00–16:00" in t
