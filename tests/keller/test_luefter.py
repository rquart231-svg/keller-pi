"""Lüfter-Regel im Keller."""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "keller"))
from logic import FanLogic, dewpoint  # noqa: E402

C = yaml.safe_load((ROOT / "config/app.yaml").read_text(encoding="utf-8"))["keller"]["fan"]


def an(innen, aussen, manual=None, now=100000):
    return FanLogic().decide(now, innen, aussen, manual, C)[0]


def test_taupunkt():
    assert dewpoint(20, 50) == pytest.approx(9.3, abs=0.1)
    assert dewpoint(20, 0) is None and dewpoint(None, 50) is None


def test_feuchter_keller_trockene_luft():
    assert an((18, 70), (5, 60))


@pytest.mark.parametrize("innen,aussen", [
    ((18, 70), (25, 40)),      # draußen wärmer
    ((18, 70), (17, 95)),      # draußen zu feucht
    ((18, 45), (5, 60)),       # schon trocken
    ((11, 80), (0, 60)),       # Frostschutz
    (None, (5, 60)), ((18, 70), None),
])
def test_bleibt_aus(innen, aussen):
    assert not an(innen, aussen)


def test_frostschutz_schlaegt_knopf():
    assert an((18, 40), (5, 60), {"mode": "on", "until": 200000})
    assert not an((10, 40), (5, 60), {"mode": "on", "until": 200000})


def test_pause_nach_hoechstlaufzeit():
    f = FanLogic()
    assert f.decide(0, (18, 70), (5, 60), None, C)[0]
    assert not f.decide(C["max_run_min"] * 60, (18, 70), (5, 60), None, C)[0]
    assert not f.decide((C["max_run_min"] + C["pause_min"]) * 60 - 1, (18, 70), (5, 60), None, C)[0]
    assert f.decide((C["max_run_min"] + C["pause_min"]) * 60, (18, 70), (5, 60), None, C)[0]
