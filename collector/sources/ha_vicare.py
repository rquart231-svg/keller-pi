"""Viessmann-Heizung ueber Home Assistant (ViCare-Integration). Keine eigenen Abrufe bei Viessmann:
HA fragt die ViCare-Cloud ohnehin jede Minute ab (Limit 1450 Abrufe/Tag je Client), wir lesen nur HA.

Liefert Zahlenwerte in den Langzeitspeicher (vicare_<wert>) und Ereignisse:
  - Anlagendruck zu niedrig (gelb/rot, Grenzen in config/app.yaml -> heating)
  - Stoerung der Heizung (Fehler-Entitaet von ViCare, falls vorhanden)
  - Heizungsdaten fehlen (ViCare-Cloud/Internet weg) -> nur Hinweis
Welche HA-Entitaet welcher Wert ist: config/app.yaml -> heating.entities (Muster, erste passende gilt).
"""
import logging
import os
import re
import time
import requests
import yaml

log = logging.getLogger("vicare")
NUM = re.compile(r"^-?\d+(\.\d+)?$")


def heat_cfg():
    return (yaml.safe_load(open("config/app.yaml")) or {}).get("heating") or {}


def find_entities(states, pats):
    """{wert: [state, ...]} nach Mustern aus der Konfiguration. Liste, weil z. B. Gas = Heizen + Warmwasser."""
    out = {}
    for key, pat in pats.items():
        rx = [re.compile(p) for p in (pat if isinstance(pat, list) else [pat])]
        hits = [s for s in states if any(r.search(s["entity_id"]) for r in rx)]
        if hits:
            out[key] = hits
    return out


def num(s):
    v = s.get("state")
    if v in ("on", "off"):
        return 1.0 if v == "on" else 0.0
    return float(v) if isinstance(v, str) and NUM.match(v) else None


class Source:
    def __init__(self, name, cfg):
        self.url = os.environ.get("HA_URL", "http://host.docker.internal:8123") + "/api/states"
        self.token = os.environ.get("HA_TOKEN", "")
        self.active = None
        self.meta = {}
        self.down_since = None
        self.diag_every = cfg.get("diag_every", 300)
        self.diag_t = 0
        self.entry_id = None
        self.diag_errors = []   # [(feature, code, status, entries)] aus der letzten Diagnose

    def _get(self, path, timeout=8):
        base = self.url.rsplit("/api/", 1)[0]
        r = requests.get(base + path, headers={"Authorization": f"Bearer {self.token}"}, timeout=timeout)
        r.raise_for_status()
        return r.json()

    def _diag(self):
        """Fehlerstatus der Heizung aus der HA-Diagnose der ViCare-Integration (rohe Viessmann-Features).
        HA legt dafuer keine Entitaet an. PyViCare beantwortet die Diagnose aus seinem 60-s-Zwischenspeicher,
        es entstehen also praktisch keine zusaetzlichen Abrufe bei Viessmann (Limit 1450/Tag)."""
        if self.entry_id is None:
            ents = [e for e in self._get("/api/config/config_entries/entry") if e.get("domain") == "vicare"]
            if not ents:
                return
            self.entry_id = ents[0]["entry_id"]
        d = self._get(f"/api/diagnostics/config_entry/{self.entry_id}", timeout=20)
        found = []

        def walk(x):
            if isinstance(x, dict):
                f = x.get("feature")
                if isinstance(f, str) and ("errorStatus" in f or f.endswith(".errors.active")
                                           or f.endswith("messages.errors.raw")):
                    pr = x.get("properties") or {}
                    code = (pr.get("errorCode") or {}).get("value")
                    st = (pr.get("status") or {}).get("value")
                    entries = (pr.get("entries") or {}).get("value")
                    found.append((f, code, st, entries))
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(d)
        self.diag_errors = found

    def read(self):
        if not self.token:
            return []
        c = heat_cfg()
        r = requests.get(self.url, headers={"Authorization": f"Bearer {self.token}"}, timeout=4)
        r.raise_for_status()
        states = r.json()
        ents = find_entities(states, c.get("entities") or {})
        out, act = [], {}
        avail = 0
        for key, ss in ents.items():
            vals = [num(s) for s in ss]
            vals = [v for v in vals if v is not None]
            avail += sum(s.get("state") not in ("unavailable", "unknown") for s in ss)
            if key.startswith("error"):
                ss = [s for s in ss if "burner_error_code" not in s["entity_id"]]   # eigene MQTT-Weiterleitung, nicht zuruecklesen
                bad = [s for s in ss if self._is_error(s, c)]
                if bad:
                    s = bad[0]
                    name = s["attributes"].get("friendly_name", s["entity_id"])
                    act[f"error:{s['entity_id']}"[:64]] = (
                        "rot", f"Heizung meldet Störung: {name} = {s['state']}"[:255],
                        "Display der Heizung ansehen, Code notieren. Ggf. Entstörtaste. Bei Gasgeruch: raus, Notruf.")
                continue
            if vals:
                # Summe fuer Verbrauchswerte (Heizen + Warmwasser), sonst erster Wert
                v = sum(vals) if key.endswith("_today") or key.endswith("_week") else vals[0]
                out.append((key, round(v, 3), ss[0]["attributes"].get("unit_of_measurement"), "heating"))
        # Fehlerstatus aus der Diagnose (alle diag_every s)
        if time.time() - self.diag_t > self.diag_every:
            self.diag_t = time.time()
            try:
                self._diag()
            except Exception as e:
                log.warning("ViCare-Diagnose nicht lesbar: %s", e)
        for f, code, st, entries in self.diag_errors:
            bad = (code not in (None, 0, "0")) or (st not in (None, "ok", "OK")) or bool(entries)
            if f.endswith("errorStatus") and code is not None:
                out.append(("burner_error_code", code_num(code), "", "heating"))
            if bad:
                det = code_text(code) if code not in (None, 0, "0") else (str(entries)[:60] if entries else f"Status {st}")
                act[f"diag:{f}"[:64]] = ("rot", f"Heizung meldet Störung: {det}"[:255],
                                         "Display der Heizung ansehen (Code steht dort auch). Ggf. Entstörtaste drücken. "
                                         "Kommt er wieder: Heizungsbauer. Bei Gasgeruch: raus, Notruf 112.")
        # Anlagendruck
        p = next((v for k, v, *_ in out if k == "pressure"), None)
        lo, crit = c.get("pressure_warn_bar", 1.2), c.get("pressure_alarm_bar", 0.8)
        hi = c.get("pressure_high_bar", 2.5)
        if p is not None and p > 0:
            if p < crit:
                act["pressure:low"] = ("rot", f"Heizungsdruck zu niedrig: {p:.1f} bar",
                                       f"Wasser nachfüllen bis ca. {c.get('pressure_target_bar', 1.8):.1f} bar "
                                       "(Manometer). Fällt er immer wieder: Leck/Ausdehnungsgefäß prüfen lassen.")
            elif p < lo:
                act["pressure:low"] = ("gelb", f"Heizungsdruck niedrig: {p:.1f} bar",
                                       f"Demnächst Wasser nachfüllen bis ca. {c.get('pressure_target_bar', 1.8):.1f} bar.")
            elif p > hi:
                act["pressure:high"] = ("gelb", f"Heizungsdruck hoch: {p:.1f} bar",
                                        "Etwas Wasser ablassen (Entlüfter/Kugelhahn). Ab ca. 3 bar öffnet das Sicherheitsventil.")
        # Daten fehlen (ViCare-Cloud bzw. Internet weg: HA setzt dann alle Werte auf "nicht verfuegbar"), erst nach
        # stale_min Minuten melden, damit kurze Aussetzer der Cloud nicht stoeren
        if ents and avail == 0:
            self.down_since = self.down_since or time.time()
        else:
            self.down_since = None
        if self.down_since and time.time() - self.down_since > c.get("stale_min", 30) * 60:
            act["stale"] = ("info", "Heizungswerte fehlen (Viessmann-Cloud/Internet nicht erreichbar)",
                            "Die Heizung selbst läuft weiter. Werte kommen wieder, sobald das Internet da ist.")
        self.active = act
        out.append(("online", 0.0 if "stale" in act else 1.0, "", "heating"))
        return out

    @staticmethod
    def _is_error(s, c):
        """Fehlerzustand einer HA-Entitaet: 0 / 0.0 / ok = kein Fehler."""
        st = str(s.get("state", "")).strip().lower()
        if st in ("", "unknown", "unavailable", "none"):
            return False
        if s["entity_id"].startswith("binary_sensor."):
            return st == "on"
        ok = [str(x).lower() for x in c.get("error_ok_states", ["0", "ok", "kein fehler", "no error", "normal"])]
        try:        # Zahlencodes als Zahl vergleichen: HA liefert den Brennercode auch als "0.0" (19.12. Fehlalarm)
            if float(st) == 0:
                return False
        except ValueError:
            pass
        return st not in ok


_CODES = None


def _codes():
    global _CODES
    if _CODES is None:
        try:
            import yaml
            with open("/app/config/vicare-codes.yaml", encoding="utf-8") as f:
                _CODES = {str(k).upper(): v for k, v in (yaml.safe_load(f) or {}).items()}
        except Exception:
            _CODES = {}
    return _CODES


def code_num(code):
    """Viessmann-Stoercode (Display hexadezimal, z. B. 'F4') als Zahl fuer VM; 0 = kein Fehler, -1 = nicht lesbar."""
    try:
        return float(int(str(code).strip(), 16))
    except (TypeError, ValueError):
        return -1.0


def code_text(code):
    """'Code F4: Kein Flammensignal …' – Codes ungleich 0 immer mit Bedeutung."""
    c = str(code).strip().upper()
    return f"Code {c}: {_codes().get(c, 'Bedeutung nicht hinterlegt, im Display bzw. ViCare-App nachsehen')}"
