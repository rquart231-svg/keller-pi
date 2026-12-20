"""Hardware am Keller-Pi: GPIO (libgpiod, Pi 5 / RP1) und BME280 (I2C).

KELLER_FAKE=1 ersetzt beides durch Attrappen (Test ohne Pi).
"""
import glob
import logging
import os

log = logging.getLogger("hw")
FAKE = bool(os.environ.get("KELLER_FAKE"))


class Gpio:
    """Hält die Leitungen fest: Eingang Wasser (Pull-up), Ausgänge Relais (Start immer AUS)."""

    def __init__(self, water, outputs, chip=None):
        self.water, self.outputs = water, list(outputs)
        self.state = {p: False for p in self.outputs}
        if FAKE:
            self.fake_wet = False
            return
        import gpiod
        from gpiod.line import Bias, Direction, Value
        self._V = Value
        path = chip or self._find_chip(gpiod)
        cfg = {water: gpiod.LineSettings(direction=Direction.INPUT, bias=Bias.PULL_UP)}
        for p in self.outputs:
            cfg[p] = gpiod.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE)
        self.req = gpiod.request_lines(path, consumer="keller", config=cfg)
        log.info("GPIO %s: Wasser %s, Ausgänge %s", path, water, self.outputs)

    @staticmethod
    def _find_chip(gpiod):
        """Pi 5: die Stiftleiste hängt am RP1 (Name je nach Kernel gpiochip0 oder gpiochip4)."""
        for p in sorted(glob.glob("/dev/gpiochip*")):
            try:
                with gpiod.Chip(p) as c:
                    if "rp1" in c.get_info().label:
                        return p
            except OSError:
                continue
        raise RuntimeError("GPIO-Chip der Stiftleiste (pinctrl-rp1) nicht gefunden")

    def wet(self):
        """True = Platte nass (Pin auf GND gezogen)."""
        if FAKE:
            return self.fake_wet
        return self.req.get_value(self.water) == self._V.INACTIVE

    def set(self, pin, on):
        if pin not in self.state:
            return
        if not FAKE:
            self.req.set_value(pin, self._V.ACTIVE if on else self._V.INACTIVE)
        self.state[pin] = bool(on)

    def all_off(self):
        for p in self.outputs:
            try:
                self.set(p, False)
            except Exception as e:
                log.error("GPIO %s nicht abschaltbar: %s", p, e)


class BME280:
    """Temperatur, Feuchte, Luftdruck. Kompensation nach Bosch-Datenblatt (Ganzzahl-/Gleitkomma-Formeln)."""

    def __init__(self, bus=1):
        self.bus_no, self.addr, self.cal = bus, None, None
        self.bus = None

    def _open(self):
        try:
            import smbus2 as smbus
        except ImportError:
            import smbus
        self.bus = smbus.SMBus(self.bus_no)
        for a in (0x76, 0x77):
            try:
                if self.bus.read_byte_data(a, 0xD0) == 0x60:
                    self.addr = a
                    break
            except OSError:
                continue
        if self.addr is None:
            raise OSError("BME280 antwortet weder auf 0x76 noch auf 0x77")
        b = self.bus.read_i2c_block_data(self.addr, 0x88, 26)
        h = self.bus.read_i2c_block_data(self.addr, 0xE1, 7)
        u16 = lambda lo, hi: lo | hi << 8
        s16 = lambda lo, hi: u16(lo, hi) - 65536 if u16(lo, hi) > 32767 else u16(lo, hi)
        s8 = lambda v: v - 256 if v > 127 else v
        self.cal = {
            "T": [u16(b[0], b[1]), s16(b[2], b[3]), s16(b[4], b[5])],
            "P": [u16(b[6], b[7])] + [s16(b[i], b[i + 1]) for i in range(8, 24, 2)],
            "H": [b[25], s16(h[0], h[1]), h[2],
                  (s8(h[3]) << 4) | (h[4] & 0x0F), (s8(h[5]) << 4) | (h[4] >> 4), s8(h[6])],
        }
        self.bus.write_byte_data(self.addr, 0xF2, 0x01)   # Feuchte x1
        self.bus.write_byte_data(self.addr, 0xF5, 0xA0)   # Standby 1 s, kein Filter
        log.info("BME280 gefunden auf 0x%02X", self.addr)

    def read(self):
        """(temp °C, rF %, Druck hPa); wirft OSError, wenn der Sensor nicht antwortet."""
        if FAKE:
            return float(os.environ.get("FAKE_T", 14.0)), float(os.environ.get("FAKE_RH", 70.0)), 1013.0
        try:
            if self.cal is None:
                self._open()
            self.bus.write_byte_data(self.addr, 0xF4, 0x25)   # T x1, P x1, ein Messvorgang (forced)
            import time
            time.sleep(0.05)
            d = self.bus.read_i2c_block_data(self.addr, 0xF7, 8)
        except OSError:
            self.cal = None
            raise
        adc_p = (d[0] << 12) | (d[1] << 4) | (d[2] >> 4)
        adc_t = (d[3] << 12) | (d[4] << 4) | (d[5] >> 4)
        adc_h = (d[6] << 8) | d[7]
        T1, T2, T3 = self.cal["T"]
        v1 = (adc_t / 16384.0 - T1 / 1024.0) * T2
        v2 = ((adc_t / 131072.0 - T1 / 8192.0) ** 2) * T3
        tf = v1 + v2
        temp = tf / 5120.0
        P1, P2, P3, P4, P5, P6, P7, P8, P9 = self.cal["P"]
        v1 = tf / 2.0 - 64000.0
        v2 = v1 * v1 * P6 / 32768.0 + v1 * P5 * 2.0
        v2 = v2 / 4.0 + P4 * 65536.0
        v1 = (P3 * v1 * v1 / 524288.0 + P2 * v1) / 524288.0
        v1 = (1.0 + v1 / 32768.0) * P1
        pres = None
        if v1:
            p = 1048576.0 - adc_p
            p = (p - v2 / 4096.0) * 6250.0 / v1
            v1 = P9 * p * p / 2147483648.0
            v2 = p * P8 / 32768.0
            pres = (p + (v1 + v2 + P7) / 16.0) / 100.0
        H1, H2, H3, H4, H5, H6 = self.cal["H"]
        hh = tf - 76800.0
        hh = (adc_h - (H4 * 64.0 + H5 / 16384.0 * hh)) * (
            H2 / 65536.0 * (1.0 + H6 / 67108864.0 * hh * (1.0 + H3 / 67108864.0 * hh)))
        hh = hh * (1.0 - H1 * hh / 524288.0)
        hum = max(0.0, min(100.0, hh))
        return round(temp, 2), round(hum, 1), round(pres, 1) if pres else None
