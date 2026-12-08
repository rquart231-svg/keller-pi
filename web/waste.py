"""Müllabfuhr-Termine der Kreiswerke Barnim (BDG), dieselbe Quelle wie die "BDG Abfall App" (Jumomind).
Abruf höchstens alle 6 h, nur im Speicher gehalten. Ort/Straße/Hausnummer in config/app.yaml unter waste."""
import time
from datetime import date

import requests
import yaml
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api")
_c = {"t": 0, "data": None, "err": None}
_ack: set[str] = set()   # weggeklickte Hinweise (für alle Geräte gleich), Schlüssel = Abholtag YYYY-MM-DD (gilt bis zur Abholung)


def _cfg():
    return (yaml.safe_load(open("config/app.yaml")) or {}).get("waste") or {}


def _kind(title: str) -> str:
    t = title.lower()
    if "bio" in t:
        return "bio"
    if "papier" in t or "ppk" in t or "pappe" in t or "blau" in t:
        return "papier"
    if "gelb" in t or "verpack" in t or "lvp" in t or "wertstoff" in t:
        return "gelb"
    if "rest" in t or "haus" in t or "schwarz" in t:
        return "rest"
    return "sonst"


def _norm(s: str) -> str:
    return (s or "").lower().replace("straße", "str").replace("strasse", "str").replace(".", "").replace(" ", "").strip()


def _fetch(cfg):
    url = f"https://{cfg.get('service', 'bdg')}.jumomind.com/mmapp/api.php"
    s = requests.Session()
    s.headers.update({"Accept-Encoding": "identity"})
    cities = s.get(url, params={"r": "cities_web"}, timeout=20).json()
    want = _norm(cfg["city"])
    city = next((c for c in cities if want in (_norm(c.get("name")), _norm(c.get("_name")))), None) \
        or next((c for c in cities if want in _norm(c.get("name")).split("-")), None)   # "Rüdnitz" findet auch "Rüdnitz-Rüdnitz"
    if not city:
        raise ValueError("Ort nicht gefunden")
    city_id, area_id = city["id"], city["area_id"]
    if city.get("has_streets"):
        streets = s.get(url, params={"r": "streets", "city_id": city_id}, timeout=20).json()
        st = next((x for x in streets if _norm(cfg.get("street")) in (_norm(x.get("name")), _norm(x.get("_name")))), None)
        if not st:
            raise ValueError("Straße nicht gefunden")
        area_id = st["area_id"]
        hn = str(cfg.get("house_number") or "").lstrip("0").lower()
        for n in st.get("houseNumbers") or []:
            if str(n[0]).lstrip("0").lower() == hn:
                area_id = n[1]
    names = {}
    for b in s.get(url, params={"r": "trash", "city_id": city_id, "area_id": area_id}, timeout=20).json():
        names[b["name"]] = b["title"]
        names.setdefault(b["_name"], b["title"])
    today = date.today().isoformat()
    out = []
    for e in s.get(url, params={"r": "dates/0", "city_id": city_id, "area_id": area_id, "ws": 3}, timeout=20).json():
        if e["day"] >= today:
            title = names.get(e["trash_name"], e["trash_name"])
            out.append({"day": e["day"], "title": title, "kind": _kind(title)})
    out.sort(key=lambda x: x["day"])
    return out[:40]


@router.get("/waste")
def waste():
    cfg = _cfg()
    if not cfg.get("city"):
        raise HTTPException(404, "Müllabfuhr nicht eingerichtet")
    if _c["data"] is None or time.time() - _c["t"] > 6 * 3600:
        try:
            _c["data"], _c["t"], _c["err"] = _fetch(cfg), time.time(), None
        except Exception as e:  # beim nächsten Aufruf in 30 min erneut
            _c["t"], _c["err"] = time.time() - 6 * 3600 + 1800, str(e)
            if _c["data"] is None:
                raise HTTPException(503, f"Abfuhrtermine nicht abrufbar: {e}")
    today = date.today().isoformat()
    return {"source": "Kreiswerke Barnim (BDG)", "dates": [d for d in _c["data"] if d["day"] >= today], "fetched": _c["t"],
            "ack": sorted(k for k in _ack if k[:10] >= today)}


@router.post("/waste/ack/{key}")
def waste_ack(key: str):
    """Hinweis wegklicken (gilt auf iPhone, PC und Fernseher)."""
    if len(key) != 10:
        raise HTTPException(400, "ungültig")
    _ack.add(key)
    return {"ok": True}
