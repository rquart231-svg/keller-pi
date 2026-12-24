"""Datencheck gegen einen echten Langzeitspeicher (VictoriaMetrics): gute Tage bleiben still, eingebaute Fehler fallen auf.
Jeder Fall benutzt einen eigenen Tag. Geschrieben wird mit dem Code des Sammlers, damit auch die Metriknamen stimmen."""
import json
import os
from datetime import date, datetime, timedelta

import pytest
import requests
import yaml

import datencheck as dc
import tsdb
from energy import TZ

VM = os.environ.get("TEST_VM_URL")
braucht_vm = pytest.mark.skipif(not VM, reason="TEST_VM_URL nicht gesetzt")


# ------------------------------------------------------------------ ohne Speicher
def test_metriknamen_gibt_es():
    """Ein Tippfehler im Namen würde sonst still 'nicht prüfbar' ergeben."""
    rm = yaml.safe_load(open("config/deye_registers.yaml"))
    keys = {"deye_" + i["key"] for g in rm["groups"] for i in g["items"]}
    used = ([s[1] for s in dc.SERIES] + [x[1] for x in dc.LIMITS] + [c[1] for c in dc.COUNTERS] + [m[1] for m in dc.MOVING]
            + [e[1] for e in dc.ENERGY] + [p for e in dc.ENERGY for p in e[2]])
    assert {u for u in used if u.startswith("deye_")} <= keys


def tag(*f):
    return {"findings": [{"id": i, "level": lv, "text": i} for i, lv in f]}


def test_meldung_rot_sofort_gelb_am_zweiten_tag():
    ids = lambda days: [a["id"] for a in dc.alerts(days)]
    assert ids({}) == []
    assert ids({"2026-12-01": tag(("a", "gelb"), ("b", "rot"))}) == ["b"]
    assert ids({"2026-12-01": tag(("a", "gelb")), "2026-12-02": tag(("a", "gelb"), ("c", "gelb"))}) == ["a"]
    assert ids({"2026-12-01": tag(("a", "gelb")), "2026-12-02": tag(("a", "gelb")), "2026-12-03": tag()}) == ["a"]   # nachgeholt
    assert ids({"2026-12-01": tag(("a", "gelb")), "2026-12-03": tag(("a", "gelb"))}) == []      # kein Folgetag


def test_rot_nach_ausfall_geht_nicht_verloren():
    """Mehrere Tage in einem Lauf nachgeholt: Rotes zählt von allen, vom allerersten Lauf nur der jüngste Tag."""
    a, b = {**tag(("x", "rot")), "t": 1000}, {**tag(), "t": 1010}
    assert [f["id"] for f in dc.alerts({"2026-12-01": a, "2026-12-02": b})] == ["x"]
    assert dc.alerts({"2026-12-01": {**a, "alt": True}, "2026-12-02": b}) == []
    assert dc.alerts({"2026-12-01": a, "2026-12-02": {**b, "t": 90000}}) == []


def test_faellige_tage():
    vor6, nach6 = datetime(2026, 12, 15, 5, 0, tzinfo=TZ), datetime(2026, 12, 15, 6, 0, tzinfo=TZ)
    assert dc.due({"days": {}}, vor6)[-1] == date(2026, 12, 13)
    assert dc.due({"days": {}}, nach6)[-1] == date(2026, 12, 14)
    assert len(dc.due({"days": {}}, nach6)) == dc.BACKFILL
    alle = {"days": {(date(2026, 12, 14) - timedelta(days=i)).isoformat(): {} for i in range(dc.BACKFILL)}}
    assert dc.due(alle, nach6) == []


def test_speicher_weg_ist_kein_gutes_ergebnis(tmp_path, monkeypatch):
    monkeypatch.setattr(dc, "FILE", str(tmp_path / "d.json"))

    def weg(*a, **k):
        raise requests.ConnectionError("weg")
    monkeypatch.setattr(dc.energy.requests, "get", weg)
    with pytest.raises(requests.ConnectionError):
        dc.step(datetime(2026, 12, 15, 7, tzinfo=TZ))
    assert dc.load()["days"] == {}


# ------------------------------------------------------------------ mit Speicher
def guter_tag(day):
    """Alle Reihen für einen fehlerfreien Lauf: {(quelle, wert): [(t, v), ...]}"""
    s, e = dc._day(day)
    ms, me = dc._day(day - timedelta(days=1))
    d = {}
    fein, markt = range(s, e, 30), range(ms, me, 900)

    def put(src, name, ts, f):
        d[(src, name)] = [(t, f(i, t)) for i, t in enumerate(ts)]
    put("deye", "grid_frequency", fein, lambda i, t: 50 + (i % 7 - 3) / 100)
    put("deye", "load_power", fein, lambda i, t: 990 + i % 21)                         # im Mittel 1000 W
    put("deye", "grid_power", fein, lambda i, t: -5 + i % 11)
    put("deye", "grid_down", fein, lambda i, t: 0)
    for n in (1, 2, 3):
        put("deye", f"grid_l{n}_voltage", fein, lambda i, t: 230 + i % 3)
    put("deye", "battery_soc", fein, lambda i, t: 60 + i * 30 // 7200)
    put("deye", "battery_power", fein, lambda i, t: -400)
    put("deye", "battery_voltage", fein, lambda i, t: 52.5)
    put("deye", "battery_temp", fein, lambda i, t: 18)
    put("deye", "pv1_power", fein, lambda i, t: 700)
    put("deye", "pv2_power", fein, lambda i, t: 300)
    for z in ("load_energy_total", "pv_energy_total"):
        put("deye", z, fein, lambda i, t: round(500 + (t - s) / 3600, 1))
    put("deye", "import_total", fein, lambda i, t: 900)
    put("deye", "export_total", fein, lambda i, t: 10)
    for ec, sm, v in (("power_load", "load_total", 55000), ("power_solar", "gen_solar", 3000),
                      ("power_wind_onshore", "gen_wind_onshore", 15000), ("power_wind_offshore", "gen_wind_offshore", 4000),
                      ("price_day_ahead", "price_day_ahead_de_lu", 17.962)):
        put("energy_charts", ec, markt, lambda i, t, v=v: v)
        put("smard", sm, markt, lambda i, t, v=v: v)
    for k in ("lignite", "hard_coal", "gas", "biomass", "hydro", "other_conventional"):
        put("smard", "gen_" + k, markt, lambda i, t: 3000)
    put("cbpf", "flow_fr", markt, lambda i, t: 1500)
    put("cbpf", "flow_pl", markt, lambda i, t: -700)
    put("cbpf", "flow_sum", markt, lambda i, t: 800)
    return d


def speichere(w):
    assert w.flush()
    requests.post(VM + "/internal/force_flush", timeout=30).raise_for_status()


def pruefe(day, aendern=lambda d: None):
    d = guter_tag(day)
    aendern(d)
    w = tsdb.Writer()
    w.url = VM + "/write"
    for (src, name), pts in d.items():
        for t, v in pts:
            w.add_market(src, name, v, t, "MW" if src != "deye" and "price" not in name else "")
    speichere(w)
    requests.post(VM + "/internal/resetRollupResultCache", timeout=30).raise_for_status()
    return dc.Check(day).run()


@braucht_vm
@pytest.mark.parametrize("day", [date(2026, 11, 3), date(2026, 10, 25), date(2026, 3, 29)], ids=["normal", "25h", "23h"])
def test_guter_tag_bleibt_still(day):
    r = pruefe(day)
    assert r["findings"] == []
    json.dumps(r)


def ersetze(key, f):
    def aendern(d):
        d[key] = [(t, f(i, t, v)) for i, (t, v) in enumerate(d[key])]
    return aendern


def tagesgang(d, versatz):
    return [(t, max(0, 9000 - 600 * abs(i - versatz - 48))) for i, (t, _) in enumerate(d[("smard", "gen_solar")])]


def loesche(key, a, b):
    def aendern(d):
        s = d[key][0][0]
        d[key] = [(t, v) for t, v in d[key] if not a * 3600 <= t - s < b * 3600]
    return aendern


FAELLE = {
    "frequenz_falsch": (ersetze(("deye", "grid_frequency"), lambda i, t, v: 57.3 if i == 500 else v), "grenze:deye_grid_frequency", "rot"),
    "negative_erzeugung": (ersetze(("energy_charts", "power_solar"), lambda i, t, v: -2000 if i == 5 else v), "grenze:energy_charts_power_solar", "rot"),
    "leistung_65528": (ersetze(("deye", "grid_power"), lambda i, t, v: 65528 if i == 9 else v), "grenze:deye_grid_power", "rot"),
    "luecke_3h": (loesche(("deye", "load_power"), 5, 8), "luecke:deye_load_power", "gelb"),
    "quelle_fehlt": (lambda d: d.pop(("cbpf", "flow_sum")), "fehlt:cbpf_flow_sum", "rot"),
    "alle_laender_fehlen": (lambda d: [d.pop(("cbpf", k)) for k in ("flow_fr", "flow_pl")], "fehlt:cbpf_flow_*", "rot"),
    "zaehler_fehlt": (lambda d: d.pop(("deye", "import_total")), "fehlt:deye_import_total", "rot"),
    "solar_smard_fehlt": (lambda d: d.pop(("smard", "gen_solar")), "fehlt:smard_gen_solar", "rot"),
    "braunkohle_fehlt": (lambda d: d.pop(("smard", "gen_lignite")), "fehlt:smard_gen_lignite", "rot"),
    "spannung_null_ohne_ausfall": (ersetze(("deye", "grid_l1_voltage"), lambda i, t, v: 0 if i > 2500 else v), "grenze:deye_grid_l1_voltage", "rot"),
    "ladestand_einzelner_nullwert": (ersetze(("deye", "battery_soc"), lambda i, t, v: 0 if i == 1234 else v), "sprung:deye_battery_soc", "gelb"),
    "zeitversatz": (lambda d: d.update({("energy_charts", "power_solar"): tagesgang(d, 0), ("smard", "gen_solar"): tagesgang(d, 4)}),
                    "vergleich:energy_charts_power_solar", "gelb"),
    "zaehler_rueckwaerts": (ersetze(("deye", "import_total"), lambda i, t, v: 850 if i > 1500 else v), "zaehler:deye_import_total", "rot"),
    "zaehler_zu_schnell": (ersetze(("deye", "export_total"), lambda i, t, v: 6563 if i > 1500 else v), "zaehler:deye_export_total", "rot"),
    "messung_haengt": (ersetze(("deye", "grid_frequency"), lambda i, t, v: 50.0 if i > 1500 else v), "haengt:deye_grid_frequency", "gelb"),
    "ladestand_springt": (ersetze(("deye", "battery_soc"), lambda i, t, v: 95 if i > 1500 else v), "sprung:deye_battery_soc", "gelb"),
    "preis_falsche_einheit": (ersetze(("smard", "price_day_ahead_de_lu"), lambda i, t, v: v * 10), "vergleich:energy_charts_price_day_ahead", "gelb"),
    "last_viertel": (ersetze(("smard", "load_total"), lambda i, t, v: v / 4), "vergleich:energy_charts_power_load", "gelb"),
    "zaehler_gegen_leistung": (ersetze(("deye", "load_power"), lambda i, t, v: v * 2), "energie:deye_load_energy_total", "gelb"),
    "land_fehlt": (lambda d: d.pop(("cbpf", "flow_pl")), "summe:cbpf_flow_sum", "gelb"),
}


@braucht_vm
@pytest.mark.parametrize("fall", FAELLE)
def test_eingebauter_fehler_faellt_auf(fall):
    aendern, kennung, stufe = FAELLE[fall]
    r = pruefe(date(2026, 7, 1) + timedelta(days=3 * list(FAELLE).index(fall)), aendern)
    assert [(f["id"], f["level"]) for f in r["findings"]] == [(kennung, stufe)]


@braucht_vm
def test_korrektur_nach_unten_wird_uebernommen(monkeypatch):
    """20.12.2026: Energy-Charts besserte die Grenzflüsse nach, der Speicher behielt je Land den größeren Wert."""
    import grid
    day = date(2025, 10, 26)                # 25 Stunden
    s, e = dc._day(day)
    fassungen = [(1, 3500, -1500), (6, 3000, -1500), (30, 3117, -2029)]     # Stunden nach dem Zeitpunkt, Import, Export
    for alter, fr, at in fassungen:
        w = tsdb.Writer()
        for t in range(s - 86400, e + 86400, 900):      # Nachbartage auch, sie dürfen nicht hineinlaufen
            monkeypatch.setattr(tsdb.time, "time", lambda t=t: t + alter * 3600)
            for land, v in (("fr", fr), ("at", at), ("sum", fr + at)):
                w.add_market("cbpf", "flow_" + land, v, t, "MW")
        speichere(w)
    monkeypatch.undo()
    a = dc.energy.one(f"avg_over_time(cbpf_flow_at[{e - s}s])", e - 1)
    assert (a, dc.energy.one(f"count_over_time(cbpf_flow_at[{e - s}s])", e - 1)) == (-2029, 100)
    # Rohpunkt-Export der Energie-Seite: ganzer Tag inkl. Mitternacht, nichts im Nachbartag
    last = {}
    out = grid.day_flows(day, day, last)
    assert out == {("fr", "2025-10-26"): [3117 * 25, 0], ("at", "2025-10-26"): [0, 2029 * 25]}
    assert last == {"2025-10-26": e - 900}


@braucht_vm
def test_alter_punkt_und_neue_fassung_zaehlen_nur_einmal():
    """Übergang: Vor dem 22.12.2026 genau auf t gespeicherte Punkte bleiben gültig, eine neue Fassung verdoppelt nichts."""
    s, e = dc._day(date(2025, 6, 10))
    w = tsdb.Writer()
    for t in range(s, e, 900):
        w.add("cbpf", "flow_be", 1000, t)
        w.add_market("cbpf", "flow_be", 700, t, "MW")
    speichere(w)
    assert [dc.energy.one(f"{f}(cbpf_flow_be[{e - s}s])", e - 1) for f in ("count_over_time", "avg_over_time")] == [96, 1000]


@braucht_vm
def test_stromausfall_ist_kein_messfehler():
    aus = lambda i, t, v: 0 if 1000 < i < 1200 else v

    def aendern(d):
        for k in ("grid_frequency", "grid_l1_voltage", "grid_l2_voltage", "grid_l3_voltage"):
            ersetze(("deye", k), aus)(d)
        ersetze(("deye", "grid_down"), lambda i, t, v: 1 if 1001 < i < 1200 else 0)(d)
    r = pruefe(date(2026, 9, 20), aendern)
    assert [f for f in r["findings"] if f["id"].startswith("grenze")] == []


@braucht_vm
def test_luecke_in_einer_quelle_ist_kein_widerspruch():
    """Fehlen SMARD die letzten 3 h, sind die übrigen Werte trotzdem gleich."""
    def aendern(d):
        d[("energy_charts", "power_solar")] = tagesgang(d, 0)
        d[("smard", "gen_solar")] = tagesgang(d, 0)[:-12]
    assert [f["id"] for f in pruefe(date(2026, 9, 23), aendern)["findings"]] == ["luecke:smard_gen_solar"]


@braucht_vm
def test_tag_fehlt_auch_wenn_es_um_mitternacht_weitergeht():
    day = date(2026, 9, 26)

    def aendern(d):
        d[("smard", "gen_solar")] = [(dc._day(day - timedelta(days=1))[1], 3000)]
    assert [(f["id"], f["level"]) for f in pruefe(day, aendern)["findings"]] == [("fehlt:smard_gen_solar", "rot")]


def test_abgebrochener_erster_lauf_meldet_keine_alten_tage(tmp_path, monkeypatch):
    monkeypatch.setattr(dc, "FILE", str(tmp_path / "d.json"))
    jetzt, n = datetime(2026, 12, 15, 7, tzinfo=TZ), [0]

    def run(self):
        n[0] += 1
        if n[0] == 3:
            raise requests.ConnectionError("weg")
        return {**tag(("x", "gelb") if self.day == date(2026, 12, 14) else ("y", "rot")), "t": 1000}
    monkeypatch.setattr(dc.Check, "run", run)
    with pytest.raises(requests.ConnectionError):
        dc.step(jetzt)
    assert len(dc.load()["days"]) == 2 and dc.alerts(dc.load()["days"]) == []      # auch mittendrin nicht
    dc.step(jetzt)
    assert len(dc.load()["days"]) == dc.BACKFILL and dc.alerts(dc.load()["days"]) == []
