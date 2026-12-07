"""Deye-Hybrid-Wechselrichter per Modbus RTU (RS485). Nur lesend (Funktion 03)."""
from pymodbus.client import ModbusSerialClient


class Source:
    def __init__(self, name, cfg):
        self.name = name
        self.cfg = cfg
        self.client = ModbusSerialClient(
            port=cfg["port"], baudrate=cfg.get("baudrate", 9600),
            bytesize=8, parity="N", stopbits=1, timeout=2,
        )
        self.slave = cfg.get("slave_id", 1)

    def _read_reg(self, addr):
        if not self.client.connected:
            self.client.connect()
        try:  # pymodbus >= 3.10 heisst der Parameter device_id, aeltere Versionen slave
            rr = self.client.read_holding_registers(addr, count=1, device_id=self.slave)
        except TypeError:
            rr = self.client.read_holding_registers(addr, count=1, slave=self.slave)
        if rr.isError():
            raise IOError(f"Modbus-Fehler bei Register {addr}: {rr}")
        return rr.registers[0]

    def read(self):
        out = []
        for r in self.cfg["registers"]:
            raw = self._read_reg(r["addr"])
            if r.get("signed") and raw >= 0x8000:
                raw -= 0x10000
            out.append((r["name"], raw * r.get("scale", 1), r.get("unit")))
        return out
