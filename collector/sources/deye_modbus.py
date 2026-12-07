"""Deye-Hybrid-Wechselrichter per Modbus RTU (RS485). NUR LESEND (Funktion 03).

Welche Register gelesen werden, steht in config/deye_registers.yaml (Gruppen mit eigenem Intervall).
Zusammenhängende Register werden in Blöcken gelesen: weniger Busverkehr, schneller.
"""
import logging
import time

import yaml
from pymodbus.client import ModbusSerialClient

log = logging.getLogger("deye")
MAX_BLOCK = 60   # Register pro Lesebefehl
MAX_GAP = 12     # kleine Lücken mitlesen statt zwei Anfragen


def _regs_of(item, base=0):
    a = base + item.get("addr", item.get("pos", 0))
    n = item.get("words", 1)
    if n == 2:
        return [a, item.get("hi", a + 1) if base == 0 else a + 1]
    return [a + k for k in range(n)]


def _blocks(addrs):
    addrs = sorted(set(addrs))
    blocks, start, prev = [], addrs[0], addrs[0]
    for a in addrs[1:]:
        if a - prev > MAX_GAP or a - start >= MAX_BLOCK:
            blocks.append((start, prev - start + 1))
            start = a
        prev = a
    blocks.append((start, prev - start + 1))
    return blocks


def decode(item, regs):
    raw = sum(r << (16 * k) for k, r in enumerate(regs))  # unteres Wort zuerst
    bits = 16 * len(regs)
    if item.get("signed") and raw >= 1 << (bits - 1):
        raw -= 1 << bits
    raw -= item.get("offset", 0)
    return raw * item.get("scale", 1)


class Source:
    def __init__(self, name, cfg):
        self.name = name
        self.cfg = cfg
        self.client = ModbusSerialClient(
            port=cfg["port"], baudrate=cfg.get("baudrate", 9600),
            bytesize=8, parity="N", stopbits=1, timeout=2,
        )
        self.slave = cfg.get("slave_id", 1)
        regmap = yaml.safe_load(open(cfg.get("register_map", "config/deye_registers.yaml")))
        # Jede Gruppe (und jedes Akkumodul) wird zu einer Lese-Aufgabe mit eigenem Intervall
        self.tasks = []
        self.codes = regmap.get("codes") or {}
        self.active = None   # aktive Warnungen/Fehler: {id: (stufe, text, was_tun)}, None = noch nie gelesen
        for g in regmap["groups"] + (regmap.get("extra_groups") or []):
            items = [(i, _regs_of(i)) for i in g["items"]]
            self.tasks.append({"id": g["id"], "interval": g.get("interval", 10), "items": items, "due": 0})
        m = regmap.get("modules") or {}
        if m.get("enabled"):
            for n in range(1, m["count"] + 1):
                base = m["base"] + (n - 1) * m["stride"]
                items = [(dict(i, key=f"module{n}_{i['key']}"), _regs_of(i, base)) for i in m["items"]]
                self.tasks.append({"id": f"module{n}", "interval": m.get("interval", 300), "items": items, "due": 0})
        for t in self.tasks:
            t["blocks"] = _blocks([a for _, rs in t["items"] for a in rs])
        self.meta = {i["key"]: i for t in self.tasks for i, _ in t["items"]}
        # Abgeleiteter Wert fuer Automationen (z. B. Kellerluefter): 0 normal, 1 warm, 2 heiss/Drosselung
        self.temp_warm = cfg.get("temp_warm_c", 65)
        self.temp_hot = cfg.get("temp_hot_c", 75)
        self.meta["temp_status"] = {"key": "temp_status", "label": "Temperatur-Status Wechselrichter", "ha": True,
                                    "lookup": {0: "normal", 1: "warm", 2: "heiß (Drosselung)"}}

    def _read_block(self, start, count):
        if not self.client.connected:
            self.client.connect()
        try:  # pymodbus >= 3.10: device_id, aeltere Versionen: slave
            rr = self.client.read_holding_registers(start, count=count, device_id=self.slave)
        except TypeError:
            rr = self.client.read_holding_registers(start, count=count, slave=self.slave)
        if rr.isError():
            raise IOError(f"Modbus-Fehler bei {start}+{count}: {rr}")
        return rr.registers

    def read(self):
        """Liest alle faelligen Gruppen. Rueckgabe: Liste (metric, value, unit, group)."""
        now = time.time()
        out = []
        for t in self.tasks:
            if now < t["due"]:
                continue
            t["due"] = now + t["interval"]
            mem = {}
            try:
                for start, count in t["blocks"]:
                    for k, v in enumerate(self._read_block(start, count)):
                        mem[start + k] = v
                    time.sleep(0.05)  # dem Bus kurz Luft lassen
            except Exception as e:
                log.warning("Gruppe %s: %s", t["id"], e)
                continue
            for item, regs in t["items"]:
                if item.get("codes") and all(r in mem for r in regs):
                    self._update_codes(item, [mem[r] for r in regs])
                if all(r in mem for r in regs):
                    out.append((item["key"], round(decode(item, [mem[r] for r in regs]), 4),
                                item.get("unit"), t["id"]))
        temps = {k: v for k, v, _, _ in out if k in ("temp_dc", "temp_ac")}
        if temps:
            t = max(temps.values())
            level = 2 if t >= self.temp_hot else 1 if t >= self.temp_warm else 0
            out.append(("temp_status", level, "", "temps"))
            if self.active is None:
                self.active = {}
            self.active.pop("temp:warm", None)
            self.active.pop("temp:hot", None)
            if level == 2:
                self.active["temp:hot"] = ("rot", f"Wechselrichter heiß ({t:.0f} °C), drosselt die Leistung",
                                           "Kellerlüftung einschalten / Tür öffnen. Später automatisch per Lüfter.")
            elif level == 1:
                self.active["temp:warm"] = ("gelb", f"Wechselrichter warm ({t:.0f} °C)",
                                            "Lüftung im Auge behalten. Ab %d °C beginnt die Drosselung." % self.temp_hot)
        return out

    def _update_codes(self, item, regs):
        """Zerlegt ein Warn-/Fehlerregister in einzelne Bits und uebersetzt sie in Klartext."""
        kind = item["codes"]                 # z. B. "alarm" oder "fault"
        table = self.codes.get(kind, {})
        level = table.get("level", "gelb")
        prefix = table.get("prefix", "")
        raw = sum(r << (16 * k) for k, r in enumerate(regs))
        if self.active is None:
            self.active = {}
        for cid in [c for c in self.active if c.startswith(kind + ":")]:
            del self.active[cid]
        bit = 0
        while raw >> bit:
            if raw >> bit & 1:
                code, text, todo = (table.get("bits", {}).get(bit) or
                                    [f"{prefix}{bit + 1:02d}", "Code ohne Beschreibung", "Im Handbuch nachschlagen."])
                self.active[f"{kind}:{bit}"] = (level, f"{code} {text}", todo)
            bit += 1
