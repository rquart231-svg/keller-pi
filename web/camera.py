"""Kamera (Reolink RLC-510A): Standbild für die Startseite.

Die Web-App holt das Bild selbst von der Kamera (HTTP-API "Snap") und gibt es weiter,
damit der Zugang nur auf dem Pi liegt (.env: REOLINK_USER, REOLINK_PASS, optional REOLINK_HOST).
Ein Bild wird höchstens alle 4 s abgeholt, egal wie viele Geräte die Seite offen haben.
Das Livebild läuft getrennt über go2rtc (siehe docker-compose.yml, config/go2rtc.yaml).
"""
import os
import threading
import time

import requests
import urllib3
from fastapi import APIRouter, HTTPException, Response

router = APIRouter()
HOST = os.environ.get("REOLINK_HOST", "192.168.178.172")
# Kamera leitet HTTP auf HTTPS um (eigenes Zertifikat, nur im Heimnetz) -> direkt HTTPS ohne Zertifikatspruefung
URL = f"https://{HOST}/cgi-bin/api.cgi"
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
MAX_AGE = 4.0
_cache = {"t": 0.0, "img": None, "err": None}
_lock = threading.Lock()


def _creds():
    u, p = os.environ.get("REOLINK_USER", ""), os.environ.get("REOLINK_PASS", "")
    return (u, p) if u and p else None


def _fetch() -> bytes:
    c = _creds()
    if not c:
        raise RuntimeError("Kein Kamera-Zugang in .env")
    base = {"cmd": "Snap", "channel": 0, "user": c[0], "password": c[1]}
    # Erst verkleinert (spart Funk/CPU), ältere Firmware kennt width/height nicht -> ohne
    for extra in ({"width": 1280, "height": 960}, {}):
        try:
            r = requests.get(URL, verify=False, allow_redirects=False,
                             params={**base, **extra, "rs": str(time.time_ns())}, timeout=6)
        except requests.RequestException as e:
            # Fehlertext von requests enthält die URL mit Passwort -> nur den Typ melden
            raise RuntimeError(f"Kamera nicht erreichbar ({type(e).__name__})") from None
        # Nur echte JPEGs annehmen (beim Hochfahren liefert die Kamera teils leere/kaputte Bilder)
        if r.ok and r.headers.get("content-type", "").startswith("image") and r.content[:2] == b"\xff\xd8" and len(r.content) > 5000:
            return r.content
    raise RuntimeError("Kamera liefert kein Bild (Zugang oder HTTP prüfen)")


@router.get("/api/camera/info")
def info():
    return {"configured": _creds() is not None, "stream": "kamera"}


@router.get("/api/camera/snap")
def snap():
    with _lock:
        if time.time() - _cache["t"] > MAX_AGE:
            try:
                _cache.update(img=_fetch(), err=None)
            except RuntimeError as e:
                _cache["err"] = str(e)
            _cache["t"] = time.time()
        img, err, t = _cache["img"], _cache["err"], _cache["t"]
    if err or not img:
        raise HTTPException(503, err or "Kein Bild")
    return Response(img, media_type="image/jpeg",
                    # eindeutige URL je Abruf (?t=) -> darf kurz im Browser liegen, damit das geprüfte Bild nicht erneut geladen wird
                    headers={"Cache-Control": "private, max-age=60", "X-Snap-Time": str(int(t))})
