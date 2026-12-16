"""Akku-Steuerung im Sammler: der einzige Teil des Systems, der an den Wechselrichter SCHREIBT.

Die Soll-Reserve rechnet die Web-App (web/control.py) und legt sie in der Tabelle `control` ab.
Hier wird sie gegen feste Grenzen geprueft und, nur bei control.mode = "aktiv", geschrieben.

Schutz:
- Nur die Register in WHITELIST, Reserve nur zwischen min_pct und max_pct.
- Nur bei Aenderung, hoechstens max_writes_day Schreibvorgaenge am Tag, danach zuruecklesen.
  Weicht der zurueckgelesene Wert ab: Meldung und fuer heute kein weiterer Schreibversuch.
- Reihenfolge: Netzladen (130) wird beim Ausschalten ZUERST, beim Einschalten ZULETZT geschrieben,
  damit der WR nie mit hoher Reserve und Netzladen gleichzeitig dasteht, ohne dass das gewollt ist.
- Soll aelter als stale_min: Monatsreserve aus config, laufendes Netzladen wird beendet.
- Netzladen per Knopf oder Notfall-Boden nur im laufenden Zeitfenster (Ende des Fensters = Ende im WR, auch ohne Pi).
"""
import json
import logging
import time
from datetime import datetime

import yaml
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Berlin")   # Zeitfenster des WR sind Ortszeit, der Container laeuft evtl. in UTC
log = logging.getLogger("control")
WHITELIST = set(range(166, 178)) | {130}
NEVER = {80, 81, 91, 92, 93, 94}
MONTHS_DEFAULT = [70, 70, 50, 35, 20, 20, 20, 20, 35, 50, 70, 70]


def _cfg():
    a = yaml.safe_load(open("config/app.yaml"))
    c = a.get("control") or {}
    return {
        "mode": c.get("mode", "anzeigen"),
        "min_pct": c.get("min_pct", 15), "max_pct": c.get("max_pct", 100),
        "floor_pct": c.get("floor_pct", 12), "floor_target_pct": c.get("floor_target_pct", 15),
        "max_writes_day": c.get("max_writes_day", 20), "stale_min": c.get("stale_min", 30),
        "months": (a.get("plan") or {}).get("reserve_monthly_pct", MONTHS_DEFAULT),
    }


def _hhmm_min(v):
    v = int(v)
    return (v // 100) * 60 + v % 100


class Controller:
    def __init__(self, interval=60):
        self.interval = interval
        self.due = 0
        self.floor = None   # laufender Notfall-Boden {"target", "until"}

    # ---------------------------------------------------------------- Tabelle
    @staticmethod
    def _kv(conn):
        with conn.cursor() as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS control (
                k VARCHAR(32) NOT NULL PRIMARY KEY, v TEXT NOT NULL, ts DATETIME(3) NOT NULL) ENGINE=InnoDB""")
            cur.execute("SELECT k, v, UNIX_TIMESTAMP(ts) FROM control")
            return {k: (json.loads(v), float(t)) for k, v, t in cur.fetchall()}

    @staticmethod
    def _put(conn, k, v):
        with conn.cursor() as cur:
            cur.execute("INSERT INTO control (k, v, ts) VALUES (%s,%s,NOW(3)) ON DUPLICATE KEY UPDATE v=VALUES(v), ts=VALUES(ts)",
                        (k, json.dumps(v)))

    # ---------------------------------------------------------------- Modbus
    @staticmethod
    def _write(src, addr, values):
        regs = set(range(addr, addr + len(values)))
        if not regs <= WHITELIST or regs & NEVER:
            raise PermissionError(f"Register {sorted(regs)} nicht freigegeben")
        if not src.client.connected:
            src.client.connect()
        try:
            rr = src.client.write_registers(addr, values, device_id=src.slave)
        except TypeError:
            rr = src.client.write_registers(addr, values, slave=src.slave)
        if rr.isError():
            raise IOError(f"WR lehnt Schreiben ab: {rr}")
        time.sleep(0.5)
        back = src._read_block(addr, len(values))
        if list(back) != list(values):
            raise IOError(f"Zurueckgelesen {back} statt {values} (Register {addr})")

    # ---------------------------------------------------------------- Takt
    def tick(self, conn, src):
        now = time.time()
        if now < self.due:
            return
        self.due = now + self.interval
        c = _cfg()
        kv = self._kv(conn)
        status = kv.get("status", ({}, 0))[0]
        today = datetime.now(TZ).strftime("%Y-%m-%d")
        if status.get("day") != today:
            status.update(day=today, writes=0, blocked=None)
        if c["mode"] == "aus":
            self._put(conn, "status", {**status, "mode": "aus", "t": now, "plan": []})
            return

        cur = dict(zip(range(130, 131), src._read_block(130, 1)))
        cur.update(zip(range(148, 178), src._read_block(148, 30)))
        soc = src.last.get("battery_soc")
        times = [_hhmm_min(cur[148 + i]) for i in range(6)]
        mnow = datetime.now(TZ).hour * 60 + datetime.now(TZ).minute
        slot = max((i for i in range(6) if times[i] <= mnow), default=5, key=lambda i: times[i])
        end_min = times[(slot + 1) % 6]
        slot_end = datetime.now(TZ).replace(hour=end_min // 60 % 24, minute=end_min % 60, second=0).timestamp()
        if slot_end <= now:
            slot_end += 86400

        # Soll-Reserve aus der Web-App, sonst Monatsreserve
        soll, ts = kv.get("soll", ({}, 0))
        stale = now - ts > c["stale_min"] * 60
        reserve = c["months"][datetime.now(TZ).month - 1] if stale or "pct" not in soll else soll["pct"]
        reserve = max(c["min_pct"], min(c["max_pct"], int(reserve)))
        why = "Monatsreserve (berechneter Wert fehlt oder ist alt)" if stale else soll.get("why", "")

        # Netzladen per Knopf
        grid, gts = kv.get("grid", ({}, 0))
        charge = None
        if grid.get("active"):
            if stale:
                grid = {"active": False, "ended": now, "reason": "Pi-Rechnung veraltet"}
            elif "until" not in grid:
                grid.update(until=slot_end, slot=slot)
            if grid.get("active") and now >= grid["until"]:
                grid = {"active": False, "ended": now, "reason": "Zeitfenster vorbei"}
            elif grid.get("active") and soc is not None and soc >= grid["target"]:
                grid = {"active": False, "ended": now, "reason": f"Ziel {grid['target']} % erreicht"}
            if grid.get("active"):
                charge = {"target": grid["target"], "slot": grid["slot"], "why": f"Knopf: mit Netz laden auf {grid['target']} %"}
            self._put(conn, "grid", grid)
        # Notfall-Boden
        if self.floor and (soc is None or soc >= self.floor["target"] or now >= self.floor["until"]):
            self.floor = None
        if not self.floor and soc is not None and soc < c["floor_pct"]:
            self.floor = {"target": c["floor_target_pct"], "until": slot_end, "slot": slot}
        if self.floor and not charge:
            charge = {"target": self.floor["target"], "slot": self.floor["slot"],
                      "why": f"Notfall-Boden: Akku unter {c['floor_pct']} %, Netz lädt auf {self.floor['target']} %"}

        want = {130: 1 if charge else 0}
        for i in range(6):
            want[166 + i] = reserve
            want[172 + i] = cur[172 + i] & ~1   # nur Bit 0 (Netz) anfassen, andere Bits so lassen
        if charge:
            i = charge["slot"]
            want[166 + i] = max(c["min_pct"], min(c["max_pct"], int(charge["target"])))   # Netz laedt genau bis zum Ziel
            want[172 + i] = cur[172 + i] | 1
        diffs = {a: (cur[a], v) for a, v in want.items() if cur[a] != v}

        # Reihenfolge: 130 aus zuerst / an zuletzt
        steps = []
        if 130 in diffs and want[130] == 0:
            steps.append((130, [0]))
        if any(166 <= a <= 171 for a in diffs):
            steps.append((166, [want[166 + i] for i in range(6)]))
        if any(172 <= a <= 177 for a in diffs):
            steps.append((172, [want[172 + i] for i in range(6)]))
        if 130 in diffs and want[130] == 1:
            steps.append((130, [1]))

        status.update(mode=c["mode"], t=now, soc=soc, reserve=reserve, why=why, stale=stale, slot=slot + 1,
                      charge=charge, plan=[{"addr": a, "values": v} for a, v in steps],
                      ist={str(a): cur[a] for a in sorted(want)})
        if steps and c["mode"] == "aktiv" and not status.get("blocked"):
            if status["writes"] + len(steps) > c["max_writes_day"]:
                status["blocked"] = f"Tageslimit {c['max_writes_day']} Schreibvorgänge erreicht"
            else:
                try:
                    for a, v in steps:
                        self._write(src, a, v)
                        status["writes"] += 1
                        log.info("Geschrieben %s = %s (%s)", a, v, charge["why"] if charge else why)
                    status["last_write"] = {"t": now, "steps": status["plan"], "why": charge["why"] if charge else why}
                    status["plan"] = []
                except Exception as e:
                    status["blocked"] = f"Schreiben fehlgeschlagen: {e}"
                    log.warning("Steuerung: %s", e)
        self._put(conn, "status", status)
