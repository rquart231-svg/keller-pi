#!/usr/bin/env python3
"""Entfernt die falsch gelesenen Leistungswerte (±655xx W) aus VictoriaMetrics.

Hintergrund: Bis Commit b85f0c0 (08.12.2026) las der Sammler kleine negative Leistungen der
Zaehler-/Intern-Register als 65528 statt -8 bzw. -65534 statt +2. VictoriaMetrics kann keine
einzelnen Punkte loeschen. Darum je Metrik: exportieren, Punkte mit |Wert| > 40 kW verwerfen
(am 35-A-Anschluss unmoeglich), Reihe loeschen, bereinigte Punkte wieder importieren.

Aufruf auf dem Pi:  python3 tools/clean_bad_sign.py           (nur zaehlen)
                    python3 tools/clean_bad_sign.py --apply   (Snapshot anlegen, dann bereinigen)
"""
import json
import sys
import urllib.parse
import urllib.request

VM = "http://127.0.0.1:8428"
LIMIT = 40000
METRICS = ["deye_meter_power", "deye_meter_l1_power", "deye_meter_l2_power", "deye_meter_l3_power",
           "deye_internal_power", "deye_x_grid_internal_ct1_power", "deye_x_grid_internal_ct2_power",
           "deye_x_grid_internal_ct3_power"]


def get(path, **params):
    with urllib.request.urlopen(f"{VM}{path}?{urllib.parse.urlencode(params, doseq=True)}", timeout=120) as r:
        return r.read()


def post(path, data=b"", **params):
    req = urllib.request.Request(f"{VM}{path}?{urllib.parse.urlencode(params, doseq=True)}", data=data, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


apply = "--apply" in sys.argv
if apply:
    print("Snapshot:", post("/snapshot/create").decode().strip())  # neuere VM-Versionen nur per POST
total_bad = 0
for m in METRICS:
    lines = [json.loads(l) for l in get("/api/v1/export", **{"match[]": m}).splitlines() if l.strip()]
    keep, bad = [], 0
    for s in lines:
        pts = [(v, t) for v, t in zip(s["values"], s["timestamps"]) if v is not None and abs(v) <= LIMIT]
        bad += len(s["values"]) - len(pts)
        if pts:
            keep.append({"metric": s["metric"], "values": [p[0] for p in pts], "timestamps": [p[1] for p in pts]})
    n = sum(len(s["values"]) for s in lines)
    print(f"{m}: {n} Punkte, davon {bad} fehlerhaft")
    total_bad += bad
    if apply and bad:
        post("/api/v1/admin/tsdb/delete_series", **{"match[]": m})
        post("/api/v1/import", "\n".join(json.dumps(s) for s in keep).encode())
        post("/internal/resetRollupResultCache")
        print(f"  -> bereinigt, {sum(len(s['values']) for s in keep)} Punkte zurueckgeschrieben")
print(f"Gesamt fehlerhaft: {total_bad}" + ("" if apply else "  (nur gezaehlt, nichts geaendert; mit --apply bereinigen)"))
