"""Lässt sich alles laden, und passen Konfiguration und Code zusammen?"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


def files(*patterns):
    return [f for p in patterns for f in sorted(ROOT.glob(p))]


def cfg(name):
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("f", files("collector/**/*.py", "web/*.py", "keller/*.py", "ops/*.py", "stimme/*.py", "tools/*.py"), ids=str)
def test_python_syntax(f):
    compile(f.read_text(encoding="utf-8-sig"), str(f), "exec")


@pytest.mark.parametrize("f", files("scripts/*.sh", "ops/*.sh", "tests/*.sh"), ids=str)
def test_shell_syntax(f):
    subprocess.run(["bash", "-n", str(f)], check=True)


def node(path):
    p = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
@pytest.mark.parametrize("f", files("web/static/*.js"), ids=str)
def test_js_syntax(f):
    node(f)


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_js_in_startseite(tmp_path):
    html = (ROOT / "web/static/index.html").read_text(encoding="utf-8")
    blocks = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert blocks
    for i, b in enumerate(blocks):
        f = tmp_path / f"b{i}.js"
        f.write_text(b, encoding="utf-8")
        node(f)


@pytest.mark.parametrize("f", files("config/*.yaml", "docker-compose.yml"), ids=str)
def test_yaml_ladbar(f):
    assert yaml.safe_load(f.read_text(encoding="utf-8"))


def register_items():
    rm = cfg("deye_registers.yaml")
    for part in ("groups", "extra_groups", "derived_groups"):
        for g in rm.get(part) or []:
            yield from g["items"]


def test_register_eindeutig():
    keys = [i["key"] for i in register_items()]
    assert len(keys) == len(set(keys)), sorted({k for k in keys if keys.count(k) > 1})


def test_akku_grenzen_sinnvoll():
    c, bat = cfg("app.yaml")["control"], cfg("app.yaml")["battery"]
    months = cfg("app.yaml")["plan"]["reserve_monthly_pct"]
    assert c["mode"] in ("aus", "anzeigen", "aktiv")
    assert bat["min_soc"] < c["floor_pct"] < c["floor_target_pct"] <= c["min_pct"] < c["max_pct"] <= 100
    assert len(months) == 12 and all(c["min_pct"] <= m <= c["max_pct"] for m in months)
    assert all(t <= c["max_pct"] for t in c["grid_targets"])


def test_quellen_haben_ein_modul():
    for name, s in cfg("sources.yaml")["sources"].items():
        assert (ROOT / "collector/sources" / f"{s['type']}.py").exists(), name
