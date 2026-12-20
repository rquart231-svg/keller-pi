"""Lüfter-Regel für den Keller (reine Logik, ohne Hardware, testbar).

Grundsatz (Nutzer 19.12.2026): Der Rohrlüfter zieht Kellerluft ab, Außenluft strömt nach.
Gelüftet wird nur, wenn die Außenluft trockener (Taupunkt) UND nicht wärmer ist als der Keller.
  - Trocknen: Keller über rh_on % und Taupunkt draußen mind. dew_margin_k unter drinnen.
  - Kühlen:   Keller ab hot_on_c °C und draußen mind. hot_margin_k kühler, nicht feuchter.
  - Frostschutz: Keller unter min_temp_c -> nie (Akkus), auch nicht von Hand.
  - Höchstens max_run_min am Stück, dann pause_min Pause; mindestens min_run_min Laufzeit.
"""
import math
import time

MIN_PAUSE = 10 * 60      # nach dem Ausschalten mindestens so lange aus (gegen Takten)


def dewpoint(t, rh):
    """Taupunkt in °C (Magnus-Formel)."""
    if t is None or not rh:
        return None
    a, b = 17.62, 243.12
    g = math.log(rh / 100.0) + a * t / (b + t)
    return b * g / (a - g)


def hm(ts):
    return time.strftime("%H:%M", time.localtime(ts))


def f1(v):
    return f"{v:.1f}".replace(".", ",")


class FanLogic:
    def __init__(self):
        self.on = False
        self.auto = True
        self.run_start = 0.0
        self.pause_until = 0.0
        self.reason = "Startet"

    def decide(self, now, inside, outside, manual, c):
        """inside/outside: (temp, rF) oder None. manual: {"mode": "on"|"off", "until": ts} oder None.
        Gibt (an?, Grund, automatisch?) zurück und merkt sich den Zustand."""
        on, reason, auto = self._want(now, inside, outside, manual, c)
        if on and not self.on:
            self.run_start = now
        if self.on and not on and auto:
            self.pause_until = max(self.pause_until, now + MIN_PAUSE)
        self.on, self.reason, self.auto = on, reason, auto
        return on, reason, auto

    def _want(self, now, inside, outside, manual, c):
        ti = inside[0] if inside else None
        if manual and now < manual.get("until", 0):
            if manual.get("mode") == "on":
                if ti is not None and ti < c["min_temp_c"]:
                    return False, f"Keller unter {c['min_temp_c']} °C: Frostschutz für die Akkus", False
                return True, f"Von Hand eingeschaltet (bis {hm(manual['until'])})", False
            return False, f"Von Hand gestoppt (Automatik ab {hm(manual['until'])})", False
        if not inside:
            return False, "Kellersensor liefert keine Werte: Automatik aus", True
        if not outside:
            return False, "Keine Außenwerte vom DWD: Automatik aus", True
        ti, rhi = inside
        to, rho = outside
        tdi, tdo = dewpoint(ti, rhi), dewpoint(to, rho)
        if ti < c["min_temp_c"]:
            return False, f"Keller {f1(ti)} °C: unter {c['min_temp_c']} °C lüftet er nicht (Frostschutz Akkus)", True
        if to > ti:
            return False, f"Draußen wärmer ({f1(to)} °C) als im Keller: Lüften würde nichts bringen", True
        if self.on and self.auto:
            humid = rhi > c["rh_off"] and tdo <= tdi - c["dew_margin_off_k"]
            hot = ti > c["hot_off_c"] and to <= ti - c["hot_margin_k"] / 2 and tdo <= tdi
        else:
            humid = rhi > c["rh_on"] and tdo <= tdi - c["dew_margin_k"]
            hot = ti >= c["hot_on_c"] and to <= ti - c["hot_margin_k"] and tdo <= tdi
        dew = f"Taupunkt draußen {f1(tdo)} °C, drinnen {f1(tdi)} °C"
        if humid or hot:
            why = (f"Kühlt: Keller {f1(ti)} °C, draußen {f1(to)} °C" if hot and not humid
                   else f"Trocknet: Keller {rhi:.0f} % Feuchte, {dew}")
            if self.on and self.auto and now - self.run_start >= c["max_run_min"] * 60:
                self.pause_until = now + c["pause_min"] * 60
                return False, f"Pause nach {c['max_run_min']} min Lüften (bis {hm(self.pause_until)})", True
            if not self.on and now < self.pause_until:
                return False, f"Pause bis {hm(self.pause_until)}, danach geht es weiter", True
            return True, why, True
        if self.on and self.auto and now - self.run_start < c["min_run_min"] * 60:
            return True, f"Läuft noch die Mindestzeit von {c['min_run_min']} min", True
        if rhi <= c["rh_on"] and ti < c["hot_on_c"]:
            return False, f"Keller trocken genug ({rhi:.0f} % Feuchte)", True
        return False, f"Außenluft nicht trocken genug ({dew})", True
