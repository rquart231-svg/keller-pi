"""Der Vermerk der Zweitprüfung gilt nur für genau den geprüften Commit."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("zp", Path(__file__).resolve().parents[2] / ".github/zweitpruefung.py")
zp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(zp)
HEAD = "abc1234def" + "0" * 30


@pytest.mark.parametrize("body,soll", [
    ("Text\n**Zweitprüfung: bestanden @abc1234**\n", True),
    ("Zweitprüfung: bestanden @" + HEAD, True),
    ("Zweitprüfung: bestanden @1111111", False),
    ("Zweitprüfung: offen", False),
    ("Zweitprüfung: bestanden @abc", False),
    ("", False), (None, False),
])
def test_vermerk(body, soll):
    assert zp.ok(body, HEAD) is soll
