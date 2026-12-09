"""Schatten-Optimierer (nur Rechnung, steuert NICHTS am Wechselrichter).

Frage: Was haette ein kluger Speicher-Planer mit dynamischem Tarif getan, und was haette der Tag gekostet?
Vorgehen wie EMHASS/Predbat: 15-min-Raster, Vorausschau bis Ende morgen (max. 48 h), rollierend neu planen.

Rechenkern = dynamische Programmierung ueber den Akkustand (in 1-%- oder 2-%-Stufen):
fuer jede Viertelstunde werden alle erlaubten Akku-Aenderungen (laden/halten/entladen) durchprobiert und der
billigste Weg bis zum Planende gewaehlt. Ohne Zusatzbibliotheken (Pi 3, 1 GB).

Regeln im Modell:
- Solar zuerst ins Haus, dann in den Akku, dann ins Netz (Einspeisegrenze, keine Verguetung bei negativem Boersenpreis).
- Akku speist nie ins Netz (nur fuers Haus entladen).
- Laden kostet Verluste (Wirkungsgrad je Richtung) und Verschleiss (ct je geladener kWh).
- Notstromreserve ist harte Untergrenze. Liegt der Akku darunter, darf er nur steigen.
- Energie ueber der Reserve am Planende bekommt einen Restwert (Median-Preis x Wirkungsgrad), sonst wuerde
  der Planer den Akku zum Horizontende sinnlos leeren.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

SLOT_H = 0.25  # 15 min


@dataclass
class Battery:
    cap_kwh: float = 20.48
    eta: float = 0.95            # Wirkungsgrad je Richtung (rund 90 % hin und zurueck)
    p_max_kw: float = 10.0       # 200 A x 51,2 V
    wear_ct: float = 3.0         # Verschleiss je geladener kWh (LFP, Annahme)
    high_soc: float = 80.0       # ueber diesem Stand altert LFP schneller ...
    high_ct_h: float = 0.1       # ... Kosten je kWh ueber high_soc und Stunde (Annahme)


@dataclass
class Inputs:
    """Je Viertelstunde (gleiche Laenge): Zeit, Hausverbrauch kWh, PV kWh, Kaufpreis brutto ct, Boerse ct."""
    t: list[int]
    load: list[float]
    pv: list[float]
    buy: list[float]
    spot: list[float]
    feed_ct: float = 7.51
    export_cap_kwh: float = 7.332 * SLOT_H
    reserve_pct: float = 70.0
    soc0_pct: float = 50.0
    bat: Battery = field(default_factory=Battery)


# --------------------------------------------------------------------------- Optimierer
def terminal_value(x: Inputs):
    """Wert einer kWh, die am Planende ueber der Reserve im Akku steckt: so viel, wie es kosten wuerde, sie in einer
    billigen Stunde (unteres Viertel der Preise) nachzuladen, abzueglich Verluste und Verschleiss. Bewusst niedrig,
    damit der Planer den Akku nicht aus Prinzip voll haelt."""
    srt = sorted(x.buy)
    if not srt:
        return 0.0
    return max(0.0, srt[len(srt) // 4] * x.bat.eta * x.bat.eta - x.bat.wear_ct)

def _step(x: Inputs, i: int, soc: float, act):
    """Ein Slot mit Aktion act = "auto" | "hold" | ("charge", Ziel-kWh). Gibt (neuer Stand kWh, Kosten ct, Info)."""
    b = x.bat
    res = x.reserve_pct / 100 * b.cap_kwh
    pmax = b.p_max_kw * SLOT_H
    net0 = x.load[i] - x.pv[i]
    d = 0.0
    if net0 < 0:                                         # PV-Ueberschuss laedt immer
        d = min(-net0 * b.eta, b.cap_kwh - soc, pmax)
    elif act == "auto":                                  # Haus aus dem Akku, nicht unter Reserve
        d = -min(net0 / b.eta, max(soc - res, 0.0), pmax)
    if isinstance(act, tuple):                           # bewusst laden bis Ziel (Netz + PV)
        d = max(d, min(act[1] - soc, pmax))
    inflow = d / b.eta if d > 0 else 0.0
    out = -d * b.eta if d < 0 else 0.0
    net = net0 + inflow - out
    c = d * b.wear_ct if d > 0 else 0.0
    c += max(0.0, soc + d - b.high_soc / 100 * b.cap_kwh) * b.high_ct_h * SLOT_H   # Alterung bei hohem Stand
    if net >= 0:
        c += net * x.buy[i]
    elif x.spot[i] >= 0:
        c -= min(-net, x.export_cap_kwh) * x.feed_ct
    return soc + d, c, (d, inflow, out, net, net0)


def optimise(x: Inputs, step_pct: int = 1):
    """Billigster Fahrplan per dynamischer Programmierung (Akkustand in step_pct-Stufen, Zwischenwerte linear).
    Aktionen je Viertelstunde: auto (Eigenverbrauch), hold (Akku aufheben, Haus aus dem Netz), laden bis Stufe k.
    Rueckgabe je Slot: soc (Ende, %), d/inflow/out (kWh), grid (kWh, + Bezug), mode."""
    b = x.bat
    n = len(x.t)
    S = 100 // step_pct
    e = b.cap_kwh * step_pct / 100
    smin = x.reserve_pct / 100 * b.cap_kwh
    term = terminal_value(x)
    V = [-max(0.0, s * e - smin) * term for s in range(S + 1)]

    def interp(Vv, soc):
        f = max(0.0, min(S, soc / e))
        lo = int(f)
        if lo >= S:
            return Vv[S]
        return Vv[lo] + (Vv[lo + 1] - Vv[lo]) * (f - lo)

    acts = ["auto", "hold"] + [("charge", k * e) for k in range(1, S + 1)]
    pol = [None] * n
    for i in range(n - 1, -1, -1):
        nv, pi = [0.0] * (S + 1), [None] * (S + 1)
        for s in range(S + 1):
            soc = s * e
            best, ba = float("inf"), "auto"
            for a in acts:
                if isinstance(a, tuple) and (a[1] <= soc + 1e-9 or a[1] > soc + b.p_max_kw * SLOT_H + e):
                    continue
                s2, c, _ = _step(x, i, soc, a)
                v = c + interp(V, s2)
                if v < best - 1e-9:
                    best, ba = v, a
            nv[s], pi[s] = best, ba
        V, pol[i] = nv, pi

    plan, soc = [], x.soc0_pct / 100 * b.cap_kwh
    for i in range(n):
        s = min(S, max(0, round(soc / e)))
        a = pol[i][s]
        soc, _, (d, inflow, out, net, net0) = _step(x, i, soc, a)
        mode = "auto"
        if isinstance(a, tuple) and inflow > max(-net0, 0.0) + 0.01:
            mode = "charge_grid"
        elif a == "hold" and net0 > 0.01:
            mode = "reserve" if soc <= smin + 0.05 else "hold"
        elif a == "auto" and net0 > 0.01 and out < net0 - 0.01 and soc <= smin + 0.05:
            mode = "reserve"
        plan.append({"t": x.t[i], "soc": round(100 * soc / b.cap_kwh, 1), "d": d, "inflow": inflow, "out": out,
                     "grid": net, "mode": mode})
    return plan


# --------------------------------------------------------------------------- Ausfuehrung mit Ist-Werten
def execute(x: Inputs, modes: list[str] | None, targets: list[float] | None = None):
    """Faehrt einen Tag mit echten PV-/Lastwerten. modes je Slot: auto | hold | reserve | charge_grid
    (None = immer auto, also heutiger Betrieb). charge_grid laedt bis zum geplanten Ziel-SOC.
    Rueckgabe: Summen (kWh, Euro) und Ende-SOC."""
    b = x.bat
    soc = x.soc0_pct / 100 * b.cap_kwh
    res = x.reserve_pct / 100 * b.cap_kwh
    pmax = b.p_max_kw * SLOT_H
    imp = exp = eur = gch = wear = 0.0
    for i in range(len(x.t)):
        m = modes[i] if modes else "auto"
        net0 = x.load[i] - x.pv[i]
        d = 0.0
        if net0 < 0:                                    # PV-Ueberschuss in den Akku
            d = min(-net0 * b.eta, b.cap_kwh - soc, pmax)
        elif m in ("auto", "reserve"):                  # Haus aus dem Akku, nicht unter Reserve
            d = -min(net0 / b.eta, max(soc - res, 0.0), pmax)
        elif m == "hold" and targets:                   # aufheben: nur bis zum geplanten Stand entladen
            floor = max(res, targets[i] / 100 * b.cap_kwh)
            d = -min(net0 / b.eta, max(soc - floor, 0.0), pmax)
        if m == "charge_grid" and targets:
            tgt = targets[i] / 100 * b.cap_kwh
            d = max(d, min(tgt - soc, pmax))
        inflow = d / b.eta if d > 0 else 0.0
        out = -d * b.eta if d < 0 else 0.0
        net = net0 + inflow - out
        if d > 0:
            wear += d * b.wear_ct
            gch += max(0.0, inflow - max(-net0, 0.0))
        soc += d
        if net >= 0:
            imp += net
            eur += net * x.buy[i] / 100
        else:
            e2 = min(-net, x.export_cap_kwh)
            exp += e2
            if x.spot[i] >= 0:
                eur -= e2 * x.feed_ct / 100
    return {"import_kwh": imp, "export_kwh": exp, "eur": eur, "wear_eur": wear / 100,
            "grid_charge_kwh": gch, "soc_end_pct": 100 * soc / b.cap_kwh}


def price_limit_modes(x: Inputs, limit_ct: float, max_soc: float = 80.0):
    """Vergleich 'einfache Preisgrenze' (wie evcc): Netzladen, solange der Endpreis unter der Grenze liegt
    und die PV-Prognose der naechsten 24 h den Verbrauch nicht deckt. Ziel max_soc."""
    modes, tg = [], []
    n = len(x.t)
    for i in range(n):
        j = min(n, i + 96)
        short = sum(x.pv[i:j]) < sum(x.load[i:j])
        cg = x.buy[i] <= limit_ct and short
        modes.append("charge_grid" if cg else "auto")
        tg.append(max_soc)
    return modes, tg


# --------------------------------------------------------------------------- Erklaerung
def _hm(t, tz):
    from datetime import datetime
    return datetime.fromtimestamp(t, tz).strftime("%H:%M")


def _day(t, tz, ref):
    from datetime import datetime
    d = datetime.fromtimestamp(t, tz).date()
    r = datetime.fromtimestamp(ref, tz).date()
    return "heute" if d == r else "morgen" if (d - r).days == 1 else d.strftime("%d.%m.")


def explain(x: Inputs, plan, tz, now_ts):
    """Bloecke gleicher Entscheidung mit Begruendung in Alltagssprache."""
    b = x.bat
    out = []
    i, n = 0, len(plan)
    while i < n:
        m = plan[i]["mode"]
        j = i
        while j + 1 < n and plan[j + 1]["mode"] == m:
            j += 1
        blk = plan[i:j + 1]
        t0, t1 = blk[0]["t"], blk[-1]["t"] + 900
        when = f"{_day(t0, tz, now_ts)} {_hm(t0, tz)}–{_hm(t1, tz)}"
        soc_a = plan[i - 1]["soc"] if i else x.soc0_pct
        soc_b = blk[-1]["soc"]
        avg = lambda a: sum(a) / len(a) if a else 0
        price = avg([x.buy[k] for k in range(i, j + 1)])
        if m == "charge_grid":
            kwh = sum(max(0.0, p["inflow"] - max(x.pv[i + q] - x.load[i + q], 0)) for q, p in enumerate(blk))
            later = [k for k in range(j + 1, n) if plan[k]["out"] > 0.01]
            pl = avg([x.buy[k] for k in later]) if later else None
            store = price / (b.eta * b.eta) + b.wear_ct
            pv_next = sum(x.pv[j + 1:min(n, j + 97)])
            ld_next = sum(x.load[j + 1:min(n, j + 97)])
            why = (f"Strom kostet hier nur Ø {price:.1f} ct. Mit Verlusten und Verschleiß kostet die gespeicherte kWh "
                   f"{store:.1f} ct.")
            if pl:
                why += f" Später wird sie für Ø {pl:.1f} ct gebraucht."
            why += f" PV in den 24 h danach nur {pv_next:.1f} kWh bei {ld_next:.1f} kWh Bedarf."
            out.append({"mode": m, "when": when, "title": f"Netzladen {kwh:.1f} kWh, Akku {soc_a:.0f} → {soc_b:.0f} %",
                        "why": why, "t0": t0, "t1": t1})
        elif m == "hold":
            later = [k for k in range(j + 1, n) if plan[k]["out"] > 0.01]
            pl = max((x.buy[k] for k in later), default=None)
            why = f"Jetzt Ø {price:.1f} ct. Der Akku wird für später aufgehoben"
            why += f", dann bis {pl:.1f} ct." if pl else "."
            out.append({"mode": m, "when": when, "title": f"Akku aufheben ({soc_a:.0f} → {soc_b:.0f} %), Haus überwiegend aus dem Netz",
                        "why": why, "t0": t0, "t1": t1})
        elif m == "reserve":
            if max(soc_a, soc_b) < x.reserve_pct - 1:
                ttl = f"Akku unter der Reserve ({soc_b:.0f} % < {x.reserve_pct:.0f} %), Haus aus dem Netz"
                why = (f"Der Akku wird nicht weiter entladen. Er füllt sich mit Solar oder, wenn es sich lohnt, mit "
                       f"günstigem Netzstrom. Netzpreis Ø {price:.1f} ct.")
            else:
                ttl = f"Reserve {x.reserve_pct:.0f} % erreicht, Haus aus dem Netz"
                why = f"Unter die Notstromreserve wird nie entladen. Netzpreis Ø {price:.1f} ct."
            out.append({"mode": m, "when": when, "title": ttl, "why": why, "t0": t0, "t1": t1})
        else:
            pv = sum(x.pv[k] for k in range(i, j + 1))
            ld = sum(x.load[k] for k in range(i, j + 1))
            if pv > ld:
                ttl = f"Solar deckt das Haus, Überschuss in den Akku ({soc_a:.0f} → {soc_b:.0f} %)"
            elif soc_b < soc_a - 0.5:
                ttl = f"Haus aus dem Akku ({soc_a:.0f} → {soc_b:.0f} %)"
            else:
                ttl = "Normalbetrieb"
            out.append({"mode": m, "when": when, "title": ttl,
                        "why": f"PV {pv:.1f} kWh, Verbrauch {ld:.1f} kWh, Netzpreis Ø {price:.1f} ct.",
                        "t0": t0, "t1": t1})
        i = j + 1
    # Nachkauf in Etappen sichtbar machen: "nur so viel, wie bis zum naechsten guenstigeren Fenster reicht"
    ch = [k for k, o in enumerate(out) if o["mode"] == "charge_grid"]
    for a, b2 in zip(ch, ch[1:]):
        o, nx = out[a], out[b2]
        p_a = _avg_price(x, plan, o["t0"], o["t1"])
        p_b = _avg_price(x, plan, nx["t0"], nx["t1"])
        if p_b < p_a - 0.3:
            o["why"] += (f" Bewusst nicht voll: Es reicht bis {nx['when'].split('–')[0]}, "
                         f"dort ist es {p_a - p_b:.1f} ct günstiger.")
    for o in out:
        o["title"], o["why"] = de(o["title"]), de(o["why"])
    return out


def de(s: str) -> str:
    """Dezimalpunkt -> Komma (deutsche Schreibweise)."""
    import re
    return re.sub(r"(\d)\.(\d)", r"\1,\2", s)


def _avg_price(x, plan, t0, t1):
    v = [x.buy[k] for k, p in enumerate(plan) if t0 <= p["t"] < t1]
    return sum(v) / len(v) if v else 0.0


def reserve_recommendation(pv_next48_kwh: float, cap: float, e_not_day: float = 6.0, days: float = 2.0,
                           pess: float = 0.5, floor_pct: float = 10.0):
    """Notstromreserve fuer 'days' Tage Ausfall: SOC = Abschaltgrenze + (Bedarf - vorsichtige PV) / Kapazitaet."""
    need = e_not_day * days - pv_next48_kwh * pess
    pct = floor_pct + max(0.0, need) / cap * 100
    return max(20.0, min(80.0, round(pct / 5) * 5)), need
