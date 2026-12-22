"""Akku-Steuerung: der einzige Teil, der an den Wechselrichter schreibt. Hier darf nichts durchrutschen."""
import time
from types import SimpleNamespace

import pytest

import control


class Inverter:
    """Nachgebauter Wechselrichter: merkt sich alle Schreibvorgänge."""

    def __init__(self, soc=60, reserve=20, netzladen=0, defekt=False):
        self.regs = {130: netzladen}
        self.regs.update({148 + i: i * 400 for i in range(6)})       # Fenster 0:00, 4:00 ... 20:00
        self.regs.update({a: 0 for a in range(154, 166)})
        self.regs.update({166 + i: reserve for i in range(6)})
        self.regs.update({172 + i: 4 for i in range(6)})             # fremdes Bit muss erhalten bleiben
        self.last, self.slave, self.writes, self.defekt = {"battery_soc": soc}, 0, [], defekt
        self.client = SimpleNamespace(connected=True, write_registers=self._w)

    def _w(self, addr, values, device_id=None):
        self.writes.append((addr, list(values)))
        if not self.defekt:
            self.regs.update({addr + i: v for i, v in enumerate(values)})
        return SimpleNamespace(isError=lambda: False)

    def _read_block(self, a, n):
        return [self.regs[a + k] for k in range(n)]


@pytest.fixture
def lauf(monkeypatch):
    kv, cfg = {}, dict(mode="aktiv", min_pct=15, max_pct=100, floor_pct=12, floor_target_pct=15,
                       max_writes_day=20, stale_min=30, months=[70] * 12)
    monkeypatch.setattr(control, "_cfg", lambda: cfg)
    monkeypatch.setattr(control.time, "sleep", lambda s: None)
    monkeypatch.setattr(control.Controller, "_kv", staticmethod(lambda conn: dict(kv)))
    monkeypatch.setattr(control.Controller, "_put", staticmethod(lambda conn, k, v: kv.__setitem__(k, (v, time.time()))))

    def run(inv, soll=None, alter_min=0, grid=None, **c):
        cfg.update(c)
        if soll is not None:
            kv["soll"] = ({"pct": soll, "why": "Test"}, time.time() - alter_min * 60)
        if grid is not None:
            kv["grid"] = (grid, time.time())
        control.Controller().tick(None, inv)
        return kv["status"][0]
    return run


@pytest.mark.parametrize("addr", [80, 81, 91, 94, 129, 131, 165, 178, 1100])
def test_fremde_register_gesperrt(addr):
    inv = Inverter()
    with pytest.raises(PermissionError):
        control.Controller._write(inv, addr, [1])
    assert inv.writes == []


def test_schreiben_ueber_den_rand_gesperrt():
    inv = Inverter()
    with pytest.raises(PermissionError):
        control.Controller._write(inv, 177, [1, 1])
    assert inv.writes == []


def test_nur_anzeigen_schreibt_nie(lauf):
    inv = Inverter()
    assert lauf(inv, soll=50, mode="anzeigen")["plan"]
    lauf(inv, soll=50, mode="aus")
    assert inv.writes == []


def test_reserve_wird_geschrieben_und_dann_ruhe(lauf):
    inv = Inverter()
    lauf(inv, soll=50)
    assert inv.writes == [(166, [50] * 6)]
    lauf(inv, soll=50)
    assert len(inv.writes) == 1


@pytest.mark.parametrize("soll,ist", [(3, 15), (250, 100)])
def test_reserve_bleibt_in_den_grenzen(lauf, soll, ist):
    inv = Inverter()
    lauf(inv, soll=soll)
    assert inv.writes == [(166, [ist] * 6)]


def test_alte_rechnung_nimmt_monatsreserve(lauf):
    inv = Inverter()
    lauf(inv, soll=20, alter_min=45)
    assert inv.writes == [(166, [70] * 6)]


def test_ruecklesen_falsch_sperrt_weitere_versuche(lauf):
    inv = Inverter(defekt=True)
    assert "fehlgeschlagen" in lauf(inv, soll=50)["blocked"]
    lauf(inv, soll=50)
    assert len(inv.writes) == 1


def test_tageslimit(lauf):
    inv = Inverter()
    assert "Tageslimit" in lauf(inv, soll=50, max_writes_day=0)["blocked"]
    assert inv.writes == []


def test_netzladen_an_zuletzt_und_nur_ein_fenster(lauf):
    inv = Inverter(soc=60, reserve=20)
    lauf(inv, soll=20, grid={"active": True, "target": 80})
    assert inv.writes[-1] == (130, [1])
    assert sum(inv.regs[172 + i] & 1 for i in range(6)) == 1
    assert all(inv.regs[172 + i] & 4 for i in range(6))
    assert sorted(inv.regs[166 + i] for i in range(6)) == [20] * 5 + [80]


def test_netzladen_endet_am_ziel_und_schaltet_zuerst_aus(lauf):
    inv = Inverter(soc=80, reserve=20, netzladen=1)
    inv.regs[172] |= 1
    lauf(inv, soll=20, grid={"active": True, "target": 80, "until": time.time() + 3600, "slot": 0})
    assert inv.writes[0] == (130, [0])
    assert not any(inv.regs[172 + i] & 1 for i in range(6))


def test_notfall_boden_laedt_nur_bis_zum_ziel(lauf):
    inv = Inverter(soc=11, reserve=15)
    lauf(inv, soll=15)
    assert inv.regs[130] == 1
    assert max(inv.regs[166 + i] for i in range(6)) == 15


def test_ohne_ladestand_wird_nie_aus_dem_netz_geladen(lauf):
    inv = Inverter(soc=None, reserve=20)
    lauf(inv, soll=20)
    assert inv.writes == []
