"""Jede Quelle ist ein Modul mit einer Klasse `Source(name, cfg)` und Methode `read()`.

`read()` liefert eine Liste von (metric, value, unit). Fehler werfen eine Exception,
der Sammler protokolliert sie und versucht es im naechsten Intervall erneut.
"""
import importlib


def load(name: str, cfg: dict):
    module = importlib.import_module(f"sources.{cfg['type']}")
    return module.Source(name, cfg)
