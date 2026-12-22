"""Energie-Seite (web/static/netz.js): Anzeige-Regeln des Nutzers."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

JS = (Path(__file__).resolve().parents[2] / "web" / "static" / "netz.js").read_text(encoding="utf-8")


def line(name):
    m = re.search(rf"^const {name}=.*$", JS, re.M)
    assert m, name
    return m.group(0)


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_kleine_leistung_in_watt():
    code = line("f") + "\n" + line("kw") + "\nconsole.log(JSON.stringify([0,40,44,-160,994,995,1500,12345].map(kw)))"
    out = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert out == ["0 W", "40 W", "40 W", "160 W", "990 W", "1,0 kW", "1,5 kW", "12,3 kW"]


def test_oben_steht_der_bruttopreis():
    top = JS[JS.index("function topBar"):JS.index("function ticker")]
    assert "Strom brutto" in top and "D.price.now.dyn" in top


def test_keine_gigawattstunden_bei_import():
    imp = JS[JS.index('if(k=="imp")'):JS.index('if(k=="nb")')]
    assert "GWh" not in imp and "gwh(" not in imp
