"""Startseite (web/static/index.html): Regeln des Nutzers für das Hausbild."""
from pathlib import Path

HTML = (Path(__file__).resolve().parents[2] / "web" / "static" / "index.html").read_text(encoding="utf-8")


def test_gruene_stunde_nicht_im_hausbild():
    # Nutzer 24.12.: im Bild nur, was das eigene Haus betrifft (dazu Wetter, Uhrzeit, Netzfrequenz)
    assert "fxSky" not in HTML
    card = HTML[HTML.index("function mixCard"):HTML.index("function yearCard")]
    assert "Grüne Stunde" in card and "greenWhy()" in card
    assert HTML.count("Grüne Stunde ·") == 1


def test_strommix_kachel_nennt_die_echte_quelle_und_gestern_ist_keine_gruene_stunde():
    card = HTML[HTML.index("function mixCard"):HTML.index("function yearCard")]
    assert "MIX.source" in card                      # SMARD-Rückfall wird richtig benannt
    gw = HTML[HTML.index("function greenWhy"):HTML.index("function fxWeather")]
    assert "!MIX.fallback" in gw
