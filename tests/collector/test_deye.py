"""Auslesen des Wechselrichters: Vorzeichen, Skalierung, Stromausfall, Bilanz."""
import pytest

from sources import deye_modbus as dm


@pytest.fixture
def src():
    return dm.Source("deye", {"port": "/dev/null", "register_map": "config/deye_registers.yaml"})


P = {"addr": 625, "hi": 690, "words": 2, "signed": True}


@pytest.mark.parametrize("regs,soll", [
    ([500, 0], 500), ([0xFFF8, 0xFFFF], -8),
    ([0xFFF8, 0], -8),             # 08.12.: oberes Wort fehlt, wurde als 65528 gespeichert
    ([2, 0xFFFF], 2),              # 08.12.: wurde als -65534 gespeichert
])
def test_vorzeichen_leistung(regs, soll):
    assert dm.decode(P, regs) == soll


def test_skalierung_und_versatz():
    assert dm.decode({"addr": 609, "scale": 0.01}, [5002]) == pytest.approx(50.02)
    assert dm.decode({"addr": 586, "offset": 1000, "scale": 0.1}, [1215]) == pytest.approx(21.5)
    assert dm.decode({"addr": 534, "words": 2, "scale": 0.1}, [1, 1]) == pytest.approx(6553.7)   # unteres Wort zuerst


def test_bloecke_decken_alle_register(src):
    for t in src.tasks:
        have = {a + k for a, n in t["blocks"] for k in range(n)}
        assert {a for _, rs in t["items"] for a in rs} <= have
        assert all(n <= dm.MAX_BLOCK for _, n in t["blocks"])


def test_lesen_liefert_werte_mit_namen(src, monkeypatch):
    monkeypatch.setattr(dm.time, "sleep", lambda s: None)
    werte = {609: 4998, 588: 63}
    monkeypatch.setattr(src, "_read_block", lambda a, n: [werte.get(a + k, 0) for k in range(n)])
    out = {k: v for k, v, _, _ in src.read()}
    assert out["grid_frequency"] == pytest.approx(49.98)
    assert out["battery_soc"] == 63


def test_lesefehler_erfindet_keine_werte(src, monkeypatch):
    def kaputt(a, n):
        raise IOError("Bus tot")
    monkeypatch.setattr(src, "_read_block", kaputt)
    assert src.read() == []


def test_stromausfall_erst_beim_zweiten_mal(src):
    src.last.update(grid_l1_voltage=0, grid_l2_voltage=0, grid_l3_voltage=0, grid_frequency=0, battery_soc=70)
    assert src._grid_check({"grid_frequency"})[0][1] == 0.0
    assert src._grid_check({"grid_frequency"})[0][1] == 1.0
    assert "grid:down" in src.active
    src.last.update(grid_l1_voltage=230, grid_l2_voltage=230, grid_l3_voltage=230, grid_frequency=50)
    assert src._grid_check({"grid_frequency"})[0][1] == 0.0
    assert "grid:down" not in src.active


def test_tagesbilanz(src):
    src.last.update(pv_energy_today=10, import_today=5, bat_discharge_today=2,
                    load_energy_today=12, export_today=1, bat_charge_today=3)
    assert {k: v for k, v, _, _ in src._derived({"pv_energy_today"})}["inverter_loss_today"] == pytest.approx(1)
