"""Gemeinsame Bremse fuer alle Abrufe bei Energy-Charts (Fair Use: hoechstens 2 Abrufe pro Minute).

energy_charts, eu_mix und cbpf laufen in eigenen Threads; ohne gemeinsame Bremse koennten sie sich ueberlagern.
wait() vor jedem Abruf aufrufen: haelt mindestens 31 s Abstand zum letzten Abruf, egal aus welchem Thread.
"""
import threading
import time

GAP = 31
_lock = threading.Lock()
_last = [0.0]


def wait():
    with _lock:
        d = GAP - (time.time() - _last[0])
        if d > 0:
            time.sleep(d)
        _last[0] = time.time()
