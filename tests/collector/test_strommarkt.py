"""Umrechnung der Strommarkt-Daten. Beispielwerte sind echte Antworten der Quellen für den 14.12.2026, 0:00 Uhr."""
from datetime import date

import pytest

import tsdb
from sources import cbpf, energy_charts, eu_mix, smard

T = 1797202800


def test_smard_einheiten(monkeypatch):
    s = smard.Source("smard", {"weeks_back": 0})
    werte = {4169: 179.62, 410: 12024.6}

    def antwort(url):
        f = int(url.split("/")[5])
        if "index" in url:
            return {"timestamps": [T * 1000]}
        return {"series": [[T * 1000, werte.get(f)], [(T + 900) * 1000, None]]}
    monkeypatch.setattr(s, "_json", lambda url: antwort(url.replace(smard.BASE, "https://x/a/b")))
    out = {m: (t, v, u) for m, t, v, u in s.series()}
    assert out["price_day_ahead_de_lu"] == (T, pytest.approx(17.962), "ct/kWh")
    assert out["load_total"] == (T, pytest.approx(48098.4), "MW")      # MWh je Viertelstunde -> MW
    assert set(out) == {"price_day_ahead_de_lu", "load_total"}         # fehlende Werte werden nicht zu 0


@pytest.mark.parametrize("tag,wochen", [(date(2026, 12, 21), 2), (date(2026, 12, 22), 2), (date(2026, 12, 23), 1)])
def test_smard_liest_anfang_der_woche_auch_die_alte(monkeypatch, tag, wochen):
    class Heute(date):
        today = classmethod(lambda cls: tag)
    monkeypatch.setattr(smard, "date", Heute)
    monkeypatch.setattr(smard, "FILTERS", {410: ("load_total", "power")})
    s, geladen = smard.Source("smard", {}), []
    s.backfilled = True
    monkeypatch.setattr(s, "_json", lambda url: {"timestamps": [1, 2, 3]} if "index" in url else geladen.append(url) or {})
    s.series()
    assert len(geladen) == wochen


def test_energy_charts_einheiten(monkeypatch):
    s = energy_charts.Source("energy_charts", {})
    monkeypatch.setattr(s, "_get", lambda path, **p: {
        "price": {"unix_seconds": [T, T + 900], "price": [179.62, None]},
        "public_power": {"unix_seconds": [T], "production_types": [
            {"name": "Load", "data": [48098.4]}, {"name": "Fossil brown coal / lignite", "data": [8079.5]},
            {"name": "Solar", "data": [None]}]}}[path])
    out = {m: v for m, t, v, u in s.series()}
    assert out == {"price_day_ahead": pytest.approx(17.962), "power_load": 48098.4,
                   "power_fossil_brown_coal_lignite": 8079.5}


class Session:
    def __init__(self, js):
        self.js = js

    def get(self, *a, **k):
        return type("R", (), {"raise_for_status": lambda s: None, "json": lambda s: self.js})()


def test_grenzfluesse_gw_zu_mw(monkeypatch):
    monkeypatch.setattr(cbpf.ec_limit, "wait", lambda: None)
    ts, by = cbpf.fetch(Session({"unix_seconds": [T], "countries": [
        {"name": "France", "data": [1.5]}, {"name": "sum", "data": [-0.2]}, {"name": "Austria", "data": [None]}]}),
        date(2026, 12, 14), date(2026, 12, 15))
    assert by == {"fr": [1500], "sum": [-200], "at": [None]}


def test_eu_tageswerte(monkeypatch):
    monkeypatch.setattr(eu_mix.ec_limit, "wait", lambda: None)
    js = {"unix_seconds": [T + 3600 * i for i in range(24)],
          "production_types": [{"name": "Nuclear", "data": [1000] * 24}, {"name": "Load", "data": [5] * 24}]}
    out = eu_mix.fetch_days(Session(js), "fr", date(2026, 12, 14), date(2026, 12, 15))
    assert out == [("fr_nuclear", T, 24000, "MWh")]


def test_spaetere_fassung_liegt_naeher_am_zeitpunkt():
    """Im Dedup-Fenster (t-100 ms, t] gewinnt der jüngste Zeitstempel, also muss er mit dem Alter steigen."""
    ms = [round((T - tsdb.version_ts(T, T + h * 3600)) * 1000) for h in (-24, 0, 0.5, 1, 3, 24, 47.4, 47.9, 48, 336, 9000)]
    assert ms == sorted(ms, reverse=True) and len(set(ms[1:])) == len(ms) - 1
    assert all(1 <= m < tsdb.DEDUP_MS for m in ms)


def test_dedup_fenster_passt_zum_langzeitspeicher():
    assert f"-dedup.minScrapeInterval={tsdb.DEDUP_MS}ms" in open("docker-compose.yml").read()


def test_preise_behalten_ihren_zeitpunkt():
    w = tsdb.Writer()
    w.add_market("smard", "p", 17.9, T, "ct/kWh")
    w.add_market("smard", "x", None, T, "MW")
    assert w.buf == [f"smard p=17.9 {T}000000000"]


def test_speicher_puffert_bei_ausfall(monkeypatch):
    w = tsdb.Writer()
    w.add("deye", "grid_frequency", 50.01, T)
    w.add("deye", "leer", None, T)
    assert w.buf == [f"deye grid_frequency=50.01 {T}000000000"]

    def weg(*a, **k):
        raise OSError("weg")
    monkeypatch.setattr(tsdb.requests, "post", weg)
    assert not w.flush() and len(w.buf) == 1
    monkeypatch.setattr(tsdb.requests, "post", lambda *a, **k: type("R", (), {"raise_for_status": lambda s: None})())
    assert w.flush() is True and w.buf == []
