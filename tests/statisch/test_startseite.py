"""Startseite (web/static/index.html): Regeln des Nutzers für das Hausbild."""
from pathlib import Path

HTML = (Path(__file__).resolve().parents[2] / "web" / "static" / "index.html").read_text(encoding="utf-8")


def test_gruene_stunde_nicht_im_hausbild():
    # Nutzer 24.12.: im Bild nur, was das eigene Haus betrifft (dazu Wetter, Uhrzeit, Netzfrequenz)
    assert "fxSky" not in HTML
    card = HTML[HTML.index("function mixCard"):HTML.index("function yearCard")]
    assert "Grüne Stunde" in card and "greenWhy()" in card
    assert HTML.count("Grüne Stunde ·") == 1
