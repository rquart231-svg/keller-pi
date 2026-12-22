"""Der Vermerk der Zweitprüfung gilt nur für genau den geprüften Commit."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("zp", Path(__file__).resolve().parents[2] / ".github/zweitpruefung.py")
zp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(zp)
HEAD = "abc1234def" + "0" * 30


@pytest.mark.parametrize("body,soll", [
    ("Text\n**Zweitprüfung: bestanden @abc1234**\n", "success"),
    ("Zweitprüfung: bestanden @" + HEAD, "success"),
    ("Zweitprüfung: nicht bestanden @abc1234", "failure"),
    ("Zweitprüfung: bestanden @abc1234\nZweitprüfung: nicht bestanden @abc1234", "failure"),
    ("Zweitprüfung: bestanden @abc1234\nZweitprüfung: **Nicht** bestanden @`abc1234`", "failure"),
    ("Zweitprüfung: bestanden @abc1234\nZweitprüfung: offen", "pending"),
    ("Zweitprüfung: bestanden @abc1234\r\nText", "success"),
    ("<!-- Zweitprüfung: bestanden @abc1234 -->", "pending"),
    ("Zweitprüfung: bestanden @abc1234 erst nach Nachprüfung", "pending"),
    ("Zweitprüfung: bestanden @abc1234\nText `<!--` hier\nZweitprüfung: nicht bestanden @abc1234", "failure"),
    ("Zweitprüfung: bestanden @abc1234\nZweitprüfung : nicht bestanden @abc1234", "failure"),
    ("Zweitprüfung: bestanden @abc1234\nZweitprüfung nicht bestanden @abc1234", "failure"),
    ("Zweitprüfung: bestanden @abc1234\n1. Zweitprüfung: nicht bestanden @abc1234", "failure"),
    ("Zweitprüfung: bestanden @abc1234\nZweitpru\u0308fung: nicht bestanden @abc1234", "failure"),
    ("Zweitprüfung: bestanden @abc1234\n## Zweitprüfung\nnicht bestanden", "pending"),
    ("Zweitprüfung: bestanden @abc1234\n## Zweitprüfung\noffen", "pending"),
    ("Zweitprüfung: bestanden @abc1234\nZweitprüfung: bestanden @abc1234", "pending"),
    ("```\nZweitprüfung: bestanden @abc1234\n```", "pending"),
    ("> Zweitprüfung: bestanden @abc1234", "pending"),
    ("- [ ] Zweitprüfung: bestanden @abc1234", "pending"),
    ("<del>Zweitprüfung: bestanden @abc1234</del>", "pending"),
    ("Zweitprüfung: bestanden @abc1234\nDie Zweitprüfung fand nichts, Text `<!--` hier", "success"),
    ("Zweitprüfung: bestanden @1111111", "pending"),            # gilt für einen anderen Commit
    ("Zweitprüfung: nicht bestanden @1111111", "pending"),      # dort durchgefallen, inzwischen neuer Commit
    ("Zweitprüfung: offen", "pending"),
    ("Zweitprüfung: bestanden", "pending"),
    ("Zweitprüfung: bestanden @abc", "pending"),
    ("", "pending"), (None, "pending"),
])
def test_vermerk(body, soll):
    assert zp.status(body, HEAD) == soll


def test_status_geht_an_den_aktuellen_commit(monkeypatch):
    rufe = []

    def gh(*args):
        rufe.append(args)
        return {"head": {"sha": HEAD}, "body": "Zweitprüfung: offen"}
    monkeypatch.setattr(zp, "gh", gh)
    monkeypatch.setenv("REPO", "a/b")
    monkeypatch.setenv("PR", "7")
    zp.main()
    assert rufe[0] == ("repos/a/b/pulls/7",)
    assert rufe[1][0] == f"repos/a/b/statuses/{HEAD}" and "state=pending" in rufe[1]


def test_fehler_bei_github_ist_nie_still(monkeypatch):
    def gh(*args):
        raise zp.subprocess.CalledProcessError(1, "gh")
    monkeypatch.setattr(zp, "gh", gh)
    monkeypatch.setenv("REPO", "a/b")
    monkeypatch.setenv("PR", "7")
    with pytest.raises(zp.subprocess.CalledProcessError):
        zp.main()
