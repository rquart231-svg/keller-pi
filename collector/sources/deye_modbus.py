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
    # Leistungswerte mit getrenntem oberem Wort ("hi", z. B. 616/704): Der Deye fuellt das obere Wort bei
    # kleinen Werten nicht zuverlaessig mit dem Vorzeichen (gesehen 08.12.: lo=0xFFF8, hi=0 -> 65528 statt -8;
    # lo=2, hi=0xFFFF -> -65534 statt +2). Steht oben nur 0 oder 0xFFFF, gilt deshalb das untere Wort als
    # 16-Bit-Wert mit Vorzeichen. Das deckt +-32,7 kW ab, mehr kann der Hausanschluss (35 A) nicht.
    if item.get("signed") and "hi" in item and len(regs) == 2 and regs[1] in (0, 0xFFFF):
        lo = regs[0] - 0x10000 if regs[0] >= 0x8000 else regs[0]
        return (lo - item.get("offset", 0)) * item.get("scale", 1)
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
        for g in regmap.get("derived_groups") or []:
            for i in g["items"]:
                self.meta[i["key"]] = i
        self.last = {}        # letzter Wert je Messgroesse (fuer berechnete Werte)
        self.loss_avg = None
        self.loss_buf = []        # Bilanzwerte nur aus ruhigen Messungen (Median)
        self.loss_prev = None     # (load, grid, battery) der letzten Abfrage
        # Netzausfall: alle drei Netzspannungen unter grid_down_v (oder Frequenz weg), zweimal hintereinander
        self.grid_down_v = cfg.get("grid_down_v", 150)
        self.cap_kwh = cfg.get("battery_kwh", 20.48)
        self.offgrid_min_soc = cfg.get("offgrid_min_soc", 20)
        self.grid_bad = 0
        self.load_avg = None
        self.meta["grid_down"] = {"key": "grid_down", "label": "Stromausfall (Netz weg)", "ha": True,
                                  "lookup": {0: "Netz da", 1: "Stromausfall"}}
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
        self.last.update({k: v for k, v, _, _ in out})
        out += self._derived({k for k, _, _, _ in out})
        out += self._grid_check({k for k, _, _, _ in out})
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

    def runtime_h(self):
        """Geschaetzte Akku-Restlaufzeit in Stunden bei der mittleren Last der letzten Minuten."""
        soc, load = self.last.get("battery_soc"), self.load_avg
        if soc is None or not load or load < 50:
            return None
        return max(0.0, soc - self.offgrid_min_soc) / 100 * self.cap_kwh * 1000 / load

    def _grid_check(self, fresh):
        L = self.last
        if "load_power" in fresh and L.get("load_power") is not None:
            lp = max(0.0, L["load_power"])
            self.load_avg = lp if self.load_avg is None else 0.95 * self.load_avg + 0.05 * lp   # ~1-2 min Mittel
        if not ({"grid_l1_voltage", "grid_frequency"} & fresh):
            return []
        volts = [L.get(f"grid_l{n}_voltage") for n in (1, 2, 3)]
        f = L.get("grid_frequency")
        down = (all(v is not None and v < self.grid_down_v for v in volts)) or (f is not None and f < 40)
        self.grid_bad = self.grid_bad + 1 if down else 0
        if self.active is None:
            self.active = {}
        if self.grid_bad >= 2 and "grid:down" not in self.active:
            soc = L.get("battery_soc")
            rt = self.runtime_h()
            txt = "Stromausfall! Haus läuft auf Akku" + (f" ({soc:.0f} %" if soc is not None else "")
            txt += (f", reicht ca. {rt:.0f} h)" if rt is not None and rt >= 1.5 else
                    f", reicht ca. {rt * 60:.0f} min)" if rt is not None else ")" if soc is not None else "")
            self.active["grid:down"] = ("rot", txt,
                                        "Strom sparen: Herd, Backofen, Wasserkocher, Trockner, Waschmaschine, Pool, "
                                        "Heizlüfter aus. Licht nur wo nötig. Kühlschrank/Truhe zu lassen. "
                                        "Heizung läuft weiter (wenig Strom).")
        elif self.grid_bad == 0:
            self.active.pop("grid:down", None)
        return [("grid_down", 1.0 if self.grid_bad >= 2 else 0.0, "", "grid")]

    def _derived(self, fresh):
        """Eigenverbrauch/Verluste des Wechselrichters aus der Leistungs- bzw. Energiebilanz."""
        L, res = self.last, []
        need = ("pv1_power", "pv2_power", "battery_power", "grid_power", "load_power")
        if "load_power" in fresh and all(k in L for k in need):
            p = L["pv1_power"] + L["pv2_power"]  # 2 MPPT
            p += L["battery_power"] + L["grid_power"] - L["load_power"]   # Eingang minus Ausgang
            # Netz, Last und Akku werden nacheinander gelesen. Springt die Last dazwischen (Herd,
            # Wasserkocher), passen die Werte nicht zusammen und die Bilanz schlaegt um Hunderte Watt aus
            # (09.12.: 507 W beim Kochen, im Ruhebetrieb 60-80 W). Darum nur Abfragen verwenden, bei denen
            # sich Last, Netz und Akku seit der letzten Abfrage kaum geaendert haben, und davon den Median.
            cur = (L["load_power"], L["grid_power"], L["battery_power"])
            prev, self.loss_prev = self.loss_prev, cur
            if prev is not None and all(abs(a - b) < 250 for a, b in zip(cur, prev)):
                self.loss_buf = (self.loss_buf + [p])[-12:]          # ~1 min ruhige Werte
            if self.loss_buf:
                b = sorted(self.loss_buf)
                self.loss_avg = max(0.0, b[len(b) // 2])
            if self.loss_avg is not None:
                res.append(("inverter_loss_power", round(self.loss_avg, 0), "W", "selfuse"))
        if "pv_energy_today" in fresh:
            for suf, a, b in (("today", ("pv_energy_today", "import_today", "bat_discharge_today"),
                                         ("load_energy_today", "export_today", "bat_charge_today")),
                              ("total", ("pv_energy_total", "import_total", "bat_discharge_total"),
                                         ("load_energy_total", "export_total", "bat_charge_total"))):
                if all(k in L for k in a + b):
                    inn = sum(L[k] for k in a)
                    loss = inn - sum(L[k] for k in b)
                    res.append((f"inverter_loss_{suf}", round(loss, 1), "kWh", "selfuse"))
                    if suf == "today" and inn > 0:
                        res.append(("inverter_loss_share_today", round(100 * loss / inn, 1), "%", "selfuse"))
        return res
