"""Startet die Web-App, und stimmen Faktenliste und Konfiguration überein?"""
import pytest
import yaml
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    import app
    return TestClient(app.app)


@pytest.mark.parametrize("url", ["/", "/api/config", "/api/schema", "/api/fakten", "/api/datencheck", "/pi.js"])
def test_antwortet(client, url):
    assert client.get(url).status_code == 200


def test_fakten_passen_zur_konfiguration():
    import fakten
    f = {x[0]: x[2] for x in fakten.FAKTEN}
    c = yaml.safe_load(open("config/app.yaml"))
    assert f["einspeiseverguetung"] == c["feed_in"]["ct_kwh"]
    assert f["stromsteuer"] == c["tariff"]["dynamic"]["stromsteuer"]
    assert f["netzentgelt"] == c["tariff"]["dynamic"]["netzentgelt"]


def test_live_grenze_boersenpreis_in_ct():
    """Gespeichert wird ct/kWh. Die Grenze stand bis 21.12.2026 in €/MWh und hätte nie angeschlagen."""
    import fakten
    name, q, lo, hi, unit = next(c for c in fakten.CHECKS if c[0] == "Börsenpreis")
    assert unit == "ct/kWh" and lo >= -50 and hi <= 400


def test_dynamischer_endpreis():
    import energy
    d = energy.cfg()["tariff"]["dynamic"]
    netto = 10 + sum(d[k] for k in ("netzentgelt", "umlagen", "konzessionsabgabe", "stromsteuer", "marge"))
    assert energy.dyn_end(10) == pytest.approx(netto * 1.19)


def test_tag_mit_zeitumstellung():
    import energy
    laenge = lambda d: energy.local_day(d)[2] - energy.local_day(d)[1]
    assert [laenge(d) / 3600 for d in ("2026-03-29", "2026-10-25", "2026-12-21")] == [23, 25, 24]
