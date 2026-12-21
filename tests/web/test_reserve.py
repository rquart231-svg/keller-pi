"""Kluge Reserve und Speicher-Rechnung."""
from datetime import datetime

import pytest

import control
import plan_core as pc
from energy import TZ

JETZT = datetime(2026, 12, 15, 15, 0, tzinfo=TZ)


def sonne(kwh_am_tag):
    t0 = datetime(2026, 12, 15, 0, 0, tzinfo=TZ).timestamp()
    return {t0 + d * 86400 + h * 3600: kwh_am_tag / 6 for d in range(4) for h in range(9, 15)}


def test_ohne_sonne_bleibt_monatsreserve():
    assert control.smart_reserve(control.ccfg(), 70, JETZT, sonne(0))[0] == 70


@pytest.mark.parametrize("kwh", [0, 5, 15, 30, 60, 200])
def test_reserve_nie_ausserhalb(kwh):
    c = control.ccfg()
    assert c["min_pct"] <= control.smart_reserve(c, 70, JETZT, sonne(kwh))[0] <= 70


def test_mehr_sonne_nie_mehr_reserve():
    r = [control.smart_reserve(control.ccfg(), 70, JETZT, sonne(k))[0] for k in range(0, 80, 5)]
    assert r == sorted(r, reverse=True)


def eingabe(n=16, **k):
    d = dict(t=[i * 900 for i in range(n)], load=[0.5] * n, pv=[0.0] * n, buy=[30.0] * n, spot=[10.0] * n,
             reserve_pct=20, soc0_pct=30)
    return pc.Inputs(**{**d, **k})


def test_plan_haelt_die_reserve():
    plan = pc.optimise(eingabe(n=48), step_pct=2)
    assert min(p["soc"] for p in plan) >= 20 - 0.1


def test_akku_speist_nie_ins_netz():
    assert all(p["grid"] >= -1e-9 for p in pc.optimise(eingabe(), step_pct=2))


def test_energiebilanz():
    x = eingabe(pv=[1.0] * 16, load=[0.4] * 16)
    r = pc.execute(x, None)
    geladen = (r["soc_end_pct"] - 30) / 100 * x.bat.cap_kwh / x.bat.eta
    assert 16 * 0.6 == pytest.approx(geladen + r["export_kwh"] - r["import_kwh"])


def test_keine_verguetung_bei_negativem_preis():
    r = pc.execute(eingabe(pv=[2.0] * 16, spot=[-1.0] * 16, soc0_pct=100), None)
    assert r["eur"] == 0 and r["export_kwh"] > 0
