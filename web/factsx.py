"""Faktencheck Paket B: Gasspeicher (GIE AGSI+) und Netzeingriffe (netztransparenz.de: Redispatch, Abregelung).
Schluessel kommen aus der .env (GIE_API_KEY, NTP_CLIENT_ID, NTP_CLIENT_SECRET), werden nie ausgegeben.
Wenige Abrufe: Gas alle 6 h, Netzeingriffe je abgeschlossenem Monat einmal (Datei-Cache), laufender Monat alle 12 h."""
import json
import os
import time
from datetime import date, datetime, timedelta

import requests
from fastapi import APIRouter

from energy import TZ

router = APIRouter(prefix="/api/grid")
AGSI = "https://agsi.gie.eu/api"
NTP_TOKEN = "https://identity.netztransparenz.de/users/connect/token"
NTP = "https://ds.netztransparenz.de/api/v1/data"
CACHE = os.environ.get("NTP_CACHE", "/app/data/netzeingriffe.json")
_GAS = {"t": 0, "res": None}
_TOK = {"t": 0, "tok": None}
_NTP = {"t": 0, "res": None}


def _f(x):
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


@router.get("/gas")
def gas():
    """Fuellstand der deutschen Gasspeicher: heute, gleicher Tag im Vorjahr, Verlauf der letzten 400 Tage."""
    if _GAS["res"] and time.time() - _GAS["t"] < 6 * 3600:
        return _GAS["res"]
    key = os.environ.get("GIE_API_KEY", "")
    frm = (datetime.now(TZ).date() - timedelta(days=400)).isoformat()
    rows = []
    for page in (1, 2, 3):
        r = requests.get(AGSI, timeout=30, headers={"x-key": key} if key else {},
                         params={"country": "de", "from": frm, "size": 300, "page": page})
        r.raise_for_status()
        j = r.json()
        rows += j.get("data") or []
        if page >= int(j.get("last_page") or 1):
            break
    pts = sorted((x["gasDayStart"], _f(x.get("full")), _f(x.get("gasInStorage")), _f(x.get("trend")))
                 for x in rows if x.get("gasDayStart"))
    if not pts:
        return {"latest": None}
    d, full, twh, trend = pts[-1]
    ly = (date.fromisoformat(d) - timedelta(days=365)).isoformat()
    prev = next((p for p in pts if p[0] >= ly), None)
    res = {"latest": {"day": d, "full": full, "twh": round(twh, 1), "trend": trend},
           "last_year": {"day": prev[0], "full": prev[1], "twh": round(prev[2], 1)} if prev else None,
           "series": [[p[0], p[1]] for p in pts], "source": "GIE AGSI+ (Gas Infrastructure Europe)"}
    _GAS.update(t=time.time(), res=res)
    return res


def _token():
    if _TOK["tok"] and time.time() - _TOK["t"] < 3000:
        return _TOK["tok"]
    r = requests.post(NTP_TOKEN, timeout=20, data={"grant_type": "client_credentials",
                      "client_id": os.environ.get("NTP_CLIENT_ID", ""), "client_secret": os.environ.get("NTP_CLIENT_SECRET", "")})
    r.raise_for_status()
    _TOK.update(t=time.time(), tok=r.json()["access_token"])
    return _TOK["tok"]


def _csv(name, a, b):
    r = requests.get(f"{NTP}/{name}/{a}T00:00:00/{b}T23:59:59", timeout=60, headers={"Authorization": "Bearer " + _token()})
    r.raise_for_status()
    lines = r.content.decode("utf-8-sig", "replace").splitlines()
    head = [h.strip() for h in lines[0].split(";")] if lines else []
    return [dict(zip(head, ln.split(";"))) for ln in lines[1:] if ln.strip()]


def _month(y, m):
    a = date(y, m, 1)
    b = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
    out = {"rd_down_ee": 0.0, "rd_down_conv": 0.0, "rd_down_other": 0.0, "rd_up": 0.0, "curtail": 0.0}
    for x in _csv("redispatch", a.isoformat(), b.isoformat()):
        if "Probefahrt" in x.get("GRUND_DER_MASSNAHME", ""):
            continue
        mwh, art = _f(x.get("GESAMTE_ARBEIT_MWH")), x.get("PRIMAERENERGIEART", "")
        if "reduzieren" in x.get("RICHTUNG", ""):
            out["rd_down_ee" if art.startswith("Erneuer") else "rd_down_conv" if art.startswith("Konvent") else "rd_down_other"] += mwh
        else:
            out["rd_up"] += mwh
    for x in _csv("AusgewieseneABSM", a.isoformat(), b.isoformat()):
        out["curtail"] += sum(_f(x.get(k)) for k in ("H1", "H2", "T1", "T2", "T3", "T4", "T5", "T6")) * 0.25
    return {k: round(v / 1000, 1) for k, v in out.items()}       # GWh


@router.get("/eingriffe")
def eingriffe():
    """Netzeingriffe je Monat (GWh), letzte 13 Monate: Redispatch (gedrosselt nach Energieart, hochgefahren) und
    ausgewiesene Abregelung. Fertige Monate werden in einer Datei gemerkt, je Aufruf hoechstens 3 neu geladen."""
    if _NTP["res"] and time.time() - _NTP["t"] < 3600:
        return _NTP["res"]
    try:
        with open(CACHE) as fh:
            cache = json.load(fh)
    except Exception:
        cache = {}
    now = datetime.now(TZ).date()
    months = []
    y, m = now.year, now.month
    for _ in range(13):
        months.append((y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    months.reverse()
    loaded, err = 0, None
    for y, m in months:
        k = f"{y}-{m:02d}"
        cur = (y, m) == (now.year, now.month)
        c = cache.get(k)
        if c and ((not cur and not c.get("_partial")) or (cur and time.time() - c.get("_t", 0) < 12 * 3600)):
            continue
        if loaded >= 3:
            continue
        try:
            cache[k] = {**_month(y, m), "_t": time.time(), "_partial": cur}
            loaded += 1
        except Exception as e:
            err = type(e).__name__
            break
    if loaded:
        try:
            with open(CACHE + ".tmp", "w") as fh:
                json.dump(cache, fh)
            os.replace(CACHE + ".tmp", CACHE)
        except OSError:
            pass
    rows = [{"month": f"{y}-{m:02d}", **{kk: v for kk, v in cache[f'{y}-{m:02d}'].items() if not kk.startswith("_")},
             "partial": cache[f"{y}-{m:02d}"].get("_partial", False)} for y, m in months if f"{y}-{m:02d}" in cache]
    res = {"months": rows, "complete": len(rows) == len(months), "error": err,
           "source": "netztransparenz.de (Übertragungsnetzbetreiber): Redispatch, ausgewiesene Abregelung"}
    _NTP.update(t=time.time() if not err and len(rows) == len(months) else time.time() - 3300, res=res)
    return res
