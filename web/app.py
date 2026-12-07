"""Web-App: liest Messwerte aus MariaDB, schaltet Geraete ueber die Home-Assistant-API.

Home Assistant ist die Geraeteschicht (Reolink, Govee, Shelly ...). Die App muss deshalb
kein Geraeteprotokoll selbst kennen: Schalten = HA-Service aufrufen.
"""
import os

import pymysql
import requests
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="Keller")
HA_URL = os.environ.get("HA_URL", "http://host.docker.internal:8123")
HA_HEADERS = {"Authorization": f"Bearer {os.environ.get('HA_TOKEN', '')}"}


def db():
    return pymysql.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        user=os.environ["MARIADB_USER"], password=os.environ["MARIADB_PASSWORD"],
        database=os.environ["MARIADB_DATABASE"], cursorclass=pymysql.cursors.DictCursor,
    )


@app.get("/api/latest")
def latest():
    """Neuester Wert je Quelle und Messgroesse."""
    with db() as c, c.cursor() as cur:
        cur.execute("""
            SELECT m.source, m.metric, m.value, m.unit, m.ts FROM measurements m
            JOIN (SELECT source, metric, MAX(ts) ts FROM measurements
                  WHERE ts > NOW() - INTERVAL 1 HOUR GROUP BY source, metric) l
              USING (source, metric, ts)""")
        return cur.fetchall()


@app.get("/api/history")
def history(source: str, metric: str, hours: int = 24):
    with db() as c, c.cursor() as cur:
        cur.execute("""SELECT ts, value FROM measurements
                       WHERE source=%s AND metric=%s AND ts > NOW() - INTERVAL %s HOUR
                       ORDER BY ts""", (source, metric, hours))
        return cur.fetchall()


@app.get("/api/devices")
def devices():
    """Schaltbare Geraete aus Home Assistant (Licht, Schalter)."""
    r = requests.get(f"{HA_URL}/api/states", headers=HA_HEADERS, timeout=5)
    r.raise_for_status()
    return [
        {"entity_id": s["entity_id"], "state": s["state"],
         "name": s["attributes"].get("friendly_name", s["entity_id"])}
        for s in r.json() if s["entity_id"].split(".")[0] in ("light", "switch")
    ]


@app.post("/api/devices/{entity_id}/toggle")
def toggle(entity_id: str):
    domain = entity_id.split(".")[0]
    if domain not in ("light", "switch"):
        raise HTTPException(400, "Nur Licht und Schalter")
    r = requests.post(f"{HA_URL}/api/services/{domain}/toggle", headers=HA_HEADERS,
                      json={"entity_id": entity_id}, timeout=5)
    r.raise_for_status()
    return {"ok": True}


app.mount("/", StaticFiles(directory="static", html=True), name="static")
