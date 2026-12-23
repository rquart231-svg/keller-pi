"""Wind und Solar getrennt, eingespeist statt installiert (Nutzer 23.12.)."""
import re
from datetime import date, timedelta
from pathlib import Path

JS = (Path(__file__).resolve().parents[2] / "web" / "static" / "netz.js").read_text(encoding="utf-8")


def _tage(jahr, n, wind, solar, kohle):
    """n Tage mit festen Tagesmengen in MWh, Form wie energy.mix_daily()."""
    d0 = date(jahr, 1, 1)
    return [(d0 + timedelta(days=i), 0, 0, "smard", {"Wind": wind, "Solar": solar, "Braunkohle": kohle}, None) for i in range(n)]


def test_jahreswerte_wind_und_solar_getrennt_und_in_gw(monkeypatch):
    import grid
    # 365 Tage: Wind 360.000 MWh/Tag = 15 GW im Mittel, Solar 168.000 MWh/Tag = 7 GW, Kohle 432.000 = 18 GW
    monkeypatch.setattr(grid, "mix_daily", lambda: _tage(2025, 365, 360_000, 168_000, 432_000) + _tage(2026, 30, 480_000, 24_000, 456_000))
    monkeypatch.setattr(grid, "_neg_hours", lambda y: {"neg": [0] * 12, "high": [0] * 12, "hours": [0] * 12})
    grid._FACTS["res"] = None
    rows = {r["year"]: r for r in grid.facts()["years"]}
    a = rows[2025]
    assert a["wind_gw"] == 15.0 and a["solar_gw"] == 7.0
    assert a["wind"] == 37.5 and a["solar"] == 17.5 and a["ws"] == 55.0
    assert rows[2026]["wind_gw"] == 20.0 and rows[2026]["days"] == 30   # Teiljahr: nur Stunden mit Daten


def test_tageswerte_wind_und_solar_getrennt(monkeypatch):
    import energy
    monkeypatch.setattr(energy, "mix_daily", lambda: _tage(2025, 2, 300, 100, 600))
    d = energy.mix_days("2025-01-01", "2025-01-03")["days"]
    assert len(d) == 2 and d[0]["wind"] == 30.0 and d[0]["solar"] == 10.0


def test_installiert_je_jahr_aus_energy_charts(monkeypatch):
    import factsx

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"time": ["2024", "2025"], "production_types": [
                {"name": "Wind onshore", "data": [63.6, 68.1]}, {"name": "Wind offshore", "data": [9.2, 9.7]},
                {"name": "Solar DC", "data": [99.3, 116.0]}, {"name": "Solar AC", "data": [None, 104.0]}, {"name": "Battery storage (capacity)", "data": [19, 25]}]}
    monkeypatch.setattr(factsx.requests, "get", lambda *a, **k: R())
    factsx._STO["res"] = None
    cap = factsx._storage()["cap"]
    # Wechselrichterleistung fehlt 2024 -> durchgehend Modulleistung, nie gemischt
    assert cap == [{"year": 2024, "wind": 72.8, "won": 63.6, "woff": 9.2, "solar": 99.3, "solar_dc": 99.3, "solar_kind": "dc"},
                   {"year": 2025, "wind": 77.8, "won": 68.1, "woff": 9.7, "solar": 116.0, "solar_dc": 116.0, "solar_kind": "dc"}]
    # Wechselrichterleistung in allen Jahren -> durchgehend AC
    R.json = lambda self: {"time": ["2024", "2025"], "production_types": [
        {"name": "Wind onshore", "data": [63.6, 68.1]}, {"name": "Solar DC", "data": [99.3, 116.0]},
        {"name": "Solar AC", "data": [90.0, 104.0]}, {"name": "Battery storage (capacity)", "data": [19, 25]}]}
    factsx._STO["res"] = None
    cap = factsx._storage()["cap"]
    assert [(c["solar"], c["solar_kind"]) for c in cap] == [(90.0, "ac"), (104.0, "ac")]
    factsx._STO["res"] = None


def test_anlagenzahl_auf_der_seite_passt_zur_faktenliste():
    import fakten
    f = {x[0]: x[2] for x in fakten.FAKTEN}
    m = re.search(r"const WKA=\{land:(\d+),see:(\d+),stand:\"[^\"]+\",pv:([\d.]+)\}", JS)
    assert m, "WKA fehlt in netz.js"
    assert int(m[1]) + int(m[2]) == f["wea_anzahl"] and float(m[3]) == f["pv_anlagen"]
