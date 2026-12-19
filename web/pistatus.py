"""Reiter "Pi": Zustand des Keller-Pi. Die Werte sammelt der Host-Watchdog jede Minute
(ops/pi-status.py) in /run/keller-pi/status.json (Arbeitsspeicher). Hier nur lesen und weitergeben."""
import json
import os
import time

from fastapi import APIRouter

router = APIRouter(prefix="/api")
PATH = os.environ.get("PISTATUS_FILE", "/app/pistatus/status.json")


@router.get("/pi")
def pi():
    try:
        with open(PATH) as f:
            d = json.load(f)
    except FileNotFoundError:
        return {"ok": False, "reason": "Noch keine Werte (der Watchdog schreibt sie jede Minute)."}
    except ValueError:
        return {"ok": False, "reason": "Datei wird gerade geschrieben, gleich noch einmal."}
    for k in [k for k in d if k.startswith("_")]:
        del d[k]
    d["hours"] = [{"t": h["t"], **{k: round(v[0] / v[1], 1) for k, v in h.items()
                                   if isinstance(v, list) and v[1]}} for h in d.get("hours", [])]
    for day in d.get("days", {}).values():
        for s in day.values():
            s["avg"] = round(s.pop("sum") / s.pop("n"), 1) if s.get("n") else None
    d["ok"] = True
    d["age_s"] = int(time.time() - d.get("now", {}).get("ts", 0))
    return d
