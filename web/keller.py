"""Keller: Werte und Knöpfe für Lüfter, Pumpe und Wasseralarm (Dienst "keller" macht die eigentliche Arbeit).

GET  /api/keller          Messwerte (Tabelle latest, source keller) + Grund, warum der Lüfter läuft oder nicht
POST /api/keller/fan      {"action": "1h" | "stop" | "auto"}   Lüfter 1 h an / stoppen / zurück zur Automatik
POST /api/keller/ack      Wasseralarm quittieren (klappt nur, wenn der Fühler wieder trocken ist)
Die Knöpfe legen nur einen Befehl in der Tabelle control ab; der Dienst holt ihn innerhalb von 3 s ab.
"""
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import control

router = APIRouter(prefix="/api/keller")


class Fan(BaseModel):
    action: str


@router.get("")
def keller():
    with control._db() as c, c.cursor() as cur:
        control._ensure(cur)
        cur.execute("SELECT metric, value, UNIX_TIMESTAMP(ts) AS t FROM latest WHERE source='keller'")
        rows = cur.fetchall()
    m = {r["metric"]: r["value"] for r in rows}
    newest = max((float(r["t"]) for r in rows), default=0)
    st = control.kv_get(["keller_status"]).get("keller_status") or {}
    st.pop("_ts", None)
    return {"m": m, "status": st, "age": round(time.time() - newest) if newest else None,
            "online": bool(newest) and time.time() - newest < 120}


@router.post("/fan")
def fan(f: Fan):
    if f.action not in ("1h", "stop", "auto"):
        raise HTTPException(400, "action: 1h, stop oder auto")
    control.kv_set("keller_cmd", {"action": f.action, "ts": time.time()})
    return {"ok": True}


@router.post("/ack")
def ack():
    control.kv_set("keller_ack", {"ts": time.time()})
    return {"ok": True}
