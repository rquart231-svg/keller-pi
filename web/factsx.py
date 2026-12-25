"""Faktencheck Paket B: Gasspeicher (GIE AGSI+) und Netzeingriffe (netztransparenz.de: Redispatch, Abregelung).
Schluessel kommen aus der .env (GIE_API_KEY, NTP_CLIENT_ID, NTP_CLIENT_SECRET), werden nie ausgegeben.
Wenige Abrufe: Gas alle 6 h, Netzeingriffe je abgeschlossenem Monat einmal (Datei-Cache), laufender Monat alle 12 h."""
import json
import os
import time
from datetime import date, datetime, timedelta, timezone

import requests
from fastapi import APIRouter

from energy import TZ

router = APIRouter(prefix="/api/grid")
AGSI = "https://agsi.gie.eu/api"
NTP_TOKEN = "https://identity.netztransparenz.de/users/connect/token"
NTP = "https://ds.netztransparenz.de/api/v1/data"
CACHE = os.environ.get("NTP_CACHE", "/app/data/netzeingriffe.json")
_GAS = {"t": 0, "res": None}
# Zustand der externen Quellen fuer Anzeige ("Stand vom ...") und Waechter-Push bei Dauerausfall
SRC = {}


def mark(name, ok, err=None):
    s = SRC.setdefault(name, {"ok": None, "last_ok": None, "last_try": None, "fails": 0, "error": None, "fail_since": None})
    s["last_try"] = time.time()
    if ok:
        s.update(ok=True, last_ok=time.time(), fails=0, error=None, fail_since=None)
    else:
        s.update(ok=False, fail_since=s["fail_since"] or time.time(), fails=s["fails"] + 1, error=(type(err).__name__ + ": " + str(err))[:160] if err else "Fehler")


def guarded(name, cache, ttl_fail=900):
    """Decorator-Ersatz: fuehrt den Abruf aus; bei Fehler alten Stand liefern (mit stale/as_of) und in 15 min erneut."""
    def wrap(fn):
        def inner(*a, **k):
            before = cache.get("t")
            try:
                res = fn(*a, **k)
                if cache.get("t") == before and name in SRC:
                    # Nur aus dem Zwischenspeicher: kein Beleg, dass die Quelle lebt. Nach einem Fehler bleibt sie "stale",
                    # sonst setzte jeder Seitenaufruf die Ausfallzeit zurueck und der Waechter meldete nie etwas.
                    if SRC[name]["ok"] is False and isinstance(res, dict):
                        return {**res, "stale": True, "as_of": SRC[name]["last_ok"]}
                    return res
                mark(name, True)
                return res
            except Exception as e:
                mark(name, False, e)
                if cache.get("res"):
                    cache["t"] = time.time() - max(0, cache.get("ttl", 3600) - ttl_fail)
                    return {**cache["res"], "stale": True, "as_of": SRC[name]["last_ok"]}
                return {"error": "Quelle gerade nicht erreichbar", "stale": True, "as_of": None}
        inner.__name__ = fn.__name__
        inner.__doc__ = fn.__doc__
        return inner
    return wrap
_TOK = {"t": 0, "tok": None}
_NTP = {"t": 0, "res": None}


def _f(x):
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


@router.get("/gas")
def gas():
    return _gas()


_GAS["ttl"] = 6 * 3600


@guarded("Gasspeicher (AGSI+)", _GAS)
def _gas():
    """Fuellstand der deutschen Gasspeicher: heute, gleicher Tag im Vorjahr, Verlauf der letzten 400 Tage."""
    if _GAS["res"] and time.time() - _GAS["t"] < _GAS["ttl"]:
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
                 for x in rows if x.get("gasDayStart") and _f(x.get("full")) > 0)      # "-" = noch nicht gemeldet, nicht 0 %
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


RD_TAGE = os.environ.get("RD_TAGE", "/app/data/redispatch_tage.json")
RD_GRENZE = 40      # GW im Tagesmittel, mehr gedrosselte Leistung ist unmoeglich


def _rd_zeit(x, art):
    uhr = x[f"{art}_UHRZEIT"][:5]
    z = datetime.strptime(f"{x[f'{art}_DATUM']} {'00:00' if uhr == '24:00' else uhr}", "%d.%m.%Y %H:%M") + timedelta(days=uhr == "24:00")
    return z.replace(tzinfo=timezone.utc if x["ZEITZONE_VON" if art == "BEGINN" else "ZEITZONE_BIS"].strip().upper() == "UTC" else TZ).timestamp()


def rd_je_tag(zeilen):
    """Gedrosselte Leistung je Kalendertag: {tag: [GW gesamt, GW Erneuerbare]}. Eine Massnahme ueber Mitternacht zaehlt anteilig.
    Einzelne unlesbare Zeilen fallen weg; sind es mehr als 5 %, stimmt das Format nicht mehr (ValueError)."""
    je, falsch, zeilen = {}, 0, list(zeilen)
    for x in zeilen:
        if "Probefahrt" in x.get("GRUND_DER_MASSNAHME", "") or "reduzieren" not in x.get("RICHTUNG", ""):
            continue
        try:
            a, b, mwh = _rd_zeit(x, "BEGINN"), _rd_zeit(x, "ENDE"), _f(x.get("GESAMTE_ARBEIT_MWH"))
        except (KeyError, TypeError, ValueError, AttributeError):
            falsch += 1
            continue
        d = datetime.fromtimestamp(a, TZ).date()
        while True:
            n = d + timedelta(days=1)
            s, e = (datetime(z.year, z.month, z.day, tzinfo=TZ).timestamp() for z in (d, n))
            teil = (min(b, e) - max(a, s)) / (b - a) if b > a else 1
            v = je.setdefault(d.isoformat(), [0.0, 0.0])
            gw = mwh * teil / ((e - s) / 3600) / 1000
            v[0] += gw
            v[1] += gw if x.get("PRIMAERENERGIEART", "").startswith("Erneuer") else 0
            if b <= e:
                break
            d = n
    if falsch > .05 * len(zeilen):
        raise ValueError(f"Redispatch: {falsch} von {len(zeilen)} Zeilen unlesbar")
    if falsch:
        print(f"redispatch: {falsch} von {len(zeilen)} Zeilen unlesbar, weggelassen", flush=True)
    return je


def rd_datei():
    try:
        with open(RD_TAGE) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def redispatch_tage(d):
    """{tag: [GW gedrosselt, davon Erneuerbare]} fuer die letzten zwoelf Monate bis Tag d, aus einer Datei. Je Aufruf hoechstens drei
    Monate neu: der Monat von d alle 6 h, aeltere einmal am Tag, bis sie 30 Tage nach ihrem Ende geladen wurden (Nachmeldungen).
    Fehlende Monate folgen spaeter, nach einem Fehler ist eine Stunde Pause."""
    alt = rd_datei()
    if time.time() - redispatch_tage.fehler < 3600:
        return {t: v for x in alt.values() for t, v in x["tage"].items()}
    monate = [(d.year - (d.month - i <= 0), (d.month - i - 1) % 12 + 1) for i in range(13)]
    geladen, fehler = 0, None
    for i, (y, m) in enumerate(monate):
        k, a, ende = f"{y}-{m:02d}", date(y, m, 1), date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        fertig = datetime(ende.year, ende.month, ende.day, tzinfo=TZ).timestamp() + 31 * 86400
        if k in alt and (alt[k]["t"] > fertig or time.time() - alt[k]["t"] < (6 if i == 0 else 24) * 3600):
            continue
        if geladen == 3:
            break
        geladen += 1
        try:
            tage = {t: [round(z, 3) for z in v] for t, v in rd_je_tag(_csv("redispatch", a.isoformat(), ende.isoformat())).items() if t.startswith(k)}
            alt[k] = {"t": time.time(), "tage": {t: v for t, v in tage.items() if v[0] <= RD_GRENZE}}
            if len(alt[k]["tage"]) < len(tage):
                fehler = ValueError("unmoegliche Redispatch-Menge")
        except ValueError as e:         # dieser Monat ist unlesbar, die anderen gehen vielleicht
            fehler = e
        except Exception as e:
            fehler = e
            break
    if geladen:
        mark("Netzeingriffe je Tag (netztransparenz)", not fehler, fehler)
        redispatch_tage.fehler = time.time() if fehler else 0
        alt = {k: v for k, v in alt.items() if k >= f"{d.year - 2}-{d.month:02d}"}
        with open(RD_TAGE + ".tmp", "w") as fh:
            json.dump(alt, fh)
        os.replace(RD_TAGE + ".tmp", RD_TAGE)
    return {t: v for x in alt.values() for t, v in x["tage"].items()}


redispatch_tage.fehler = 0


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
        # Die Netzbetreiber melden nach: Monate bis 60 Tage nach ihrem Ende noch einmal am Tag neu laden
        frisch = (now - date(y + (m == 12), m % 12 + 1, 1)).days < 60
        if c and ((not cur and not c.get("_partial") and (not frisch or time.time() - c.get("_t", 0) < 24 * 3600)) or (cur and time.time() - c.get("_t", 0) < 12 * 3600)):
            continue
        if loaded >= 3:
            continue
        try:
            cache[k] = {**_month(y, m), "_t": time.time(), "_partial": cur}
            loaded += 1
        except Exception as e:
            err = type(e).__name__
            mark("Netzeingriffe (netztransparenz)", False, e)
            break
    if not err:
        mark("Netzeingriffe (netztransparenz)", True)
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


_STO = {"t": 0, "res": None, "ttl": 24 * 3600}



@router.get("/storage")
def storage():
    return _storage()


@guarded("Batteriespeicher (Energy-Charts)", _STO)
def _storage():
    """Batteriespeicher in Deutschland je Jahr (Energy-Charts installed_power, GW und GWh). Einmal am Tag."""
    if _STO["res"] and time.time() - _STO["t"] < _STO["ttl"]:
        return _STO["res"]
    r = requests.get("https://api.energy-charts.info/installed_power", timeout=30,
                     params={"country": "de", "time_step": "yearly", "installation_decommission": "false"})
    r.raise_for_status()
    j = r.json()
    t = j.get("time") or []
    pt = {p.get("name"): p.get("data") or [] for p in j.get("production_types") or []}
    rows = []
    for i, y in enumerate(t):
        gw = (pt.get("Battery storage (power)") or [None] * len(t))[i]
        gwh = (pt.get("Battery storage (capacity)") or [None] * len(t))[i]
        if gwh is not None:
            rows.append({"year": int(str(y)[:4]), "gw": round(gw or 0, 1), "gwh": round(gwh, 1),
                         "pump_gw": round((pt.get("Hydro pumped storage") or [0] * len(t))[i] or 0, 1)})
    res = {"years": [x for x in rows if x["year"] >= 2015], "source": "Energy-Charts (Fraunhofer ISE), installierte Leistung"}
    # Ausbau gegen gesetzliche Ziele (EEG 2023, WindSeeG), gleiche Antwort, kein zusaetzlicher Abruf
    keys = {"solar": ("Solar DC", "Solar planned (EEG 2023)"), "won": ("Wind onshore", "Wind onshore planned (EEG 2023)"),
            "woff": ("Wind offshore", "Wind offshore planned (WindSeeG)")}
    build = {}
    for k, (ist, plan) in keys.items():
        a, b = pt.get(ist) or [], pt.get(plan) or []
        build[k] = [[int(str(y)[:4]), round(a[i], 1) if i < len(a) and a[i] is not None else None,
                     round(b[i], 1) if i < len(b) and b[i] is not None else None] for i, y in enumerate(t) if int(str(y)[:4]) >= 2019]
    res["build"] = build
    # Installiert jetzt (juengstes Jahr, Energy-Charts aktualisiert monatlich aus dem Marktstammdatenregister)
    inst = {}
    for k, names in {"won": ("Wind onshore",), "woff": ("Wind offshore",), "solar": ("Solar AC", "Solar DC")}.items():
        for nm in names:
            a = pt.get(nm) or []
            ix = [i for i, v in enumerate(a) if v is not None and i < len(t)]
            if ix:
                inst[k] = {"gw": round(a[ix[-1]], 1), "year": int(str(t[ix[-1]])[:4]), "name": nm}
                break
    res["inst"] = inst
    # Installiert je Jahresende seit 2015, Wind (an Land + auf See) und Solar getrennt, GW (Nutzer 23.12.:
    # installierte Leistung nur als Vergleich neben der tatsaechlich eingespeisten Durchschnittsleistung)
    cap = []
    v = lambda nm, i: (pt.get(nm) or [])[i] if i < len(pt.get(nm) or []) else None
    yrs = [(i, int(str(y)[:4])) for i, y in enumerate(t) if int(str(y)[:4]) >= 2014 and v("Wind onshore", i) is not None]
    # Solar: Wechselrichterleistung (AC) passt zur gemessenen Einspeisung, Modulleistung (DC) nur als Zusatz/Rueckfall.
    # Eine Reihe fuer alle Jahre, nie gemischt (sonst mittelt der Jahresdurchschnitt AC und DC).
    kind = "ac" if all(v("Solar AC", i) is not None for i, _ in yrs) else "dc"
    for i, yr in yrs:
        won, woff, dc = v("Wind onshore", i), v("Wind offshore", i), v("Solar DC", i)
        sol = v("Solar AC", i) if kind == "ac" else dc
        if sol is not None:
            cap.append({"year": yr, "wind": round(won + (woff or 0), 1), "won": round(won, 1), "woff": round(woff or 0, 1),
                        "solar": round(sol, 1), "solar_dc": round(dc, 1) if dc is not None else None, "solar_kind": kind})
    res["cap"] = cap
    _STO.update(t=time.time(), res=res)
    return res


@router.get("/health")
def health():
    """Zustand der externen Quellen des Energie-Leitstands (fuer Kachel-Hinweis und Waechter)."""
    try:
        import fakten          # Plausibilitaet + Faktenliste (spaet importiert, fakten importiert factsx)
        fakten.run_checks()
    except Exception:
        pass
    now = time.time()
    return {"now": now, "sources": [{"name": k, **v, "age_h": round((now - v["last_ok"]) / 3600, 1) if v["last_ok"] else None,
                                      # Beginn der Fehlerserie: last_ok ist bei Quellen mit einem Abruf am Tag immer alt
                                      "fail_h": round((now - v["fail_since"]) / 3600, 1) if v["fail_since"] else None}
                                     for k, v in sorted(SRC.items())]}
