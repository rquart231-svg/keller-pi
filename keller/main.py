"""Keller-Steuerung: Wasserfühler, Gartenpumpe (fail-safe), Lüfter, BME280.

Eigener Dienst (Container "keller"), damit ein Fehler hier nie den Wechselrichter-Sammler stört.

Takt 1 s: Wasserfühler lesen (entprellt), Pumpe/Lüfter setzen. Alle 10 s: BME280, Werte speichern.
Alle 5 min: Außenwerte (DWD) vom Web-Dienst. Befehle (Knöpfe) kommen über die Tabelle `control`
(web/keller.py) oder per MQTT aus Home Assistant/HomeKit.

Sicherheit:
  - Alle Relais starten AUS. Die Pumpe bekommt erst Strom, wenn der erste Wasser-Check gelaufen ist.
  - Wasseralarm: Pumpe sofort aus, bleibt gesperrt bis zur Quittierung (auch nach Neustart, data/state.json).
  - Beenden (Docker stop/Neustart): alle Relais aus. Stirbt der Prozess hart, schaltet der Host-Watchdog
    die Pins aus (liest run/keller-outputs.json). Hängt der ganze Pi, startet ihn der Hardware-Watchdog neu.
  - Datenbank, MQTT, Wetter dürfen ausfallen: die Wasser-/Pumpen-Schleife läuft unabhängig weiter.
"""
import json
import logging
import os
import queue
import signal
import sys
import time

import pymysql
import requests
import yaml

import hw
import notify
from logic import FanLogic, dewpoint

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("keller")
STATE_FILE = os.environ.get("KELLER_STATE", "/app/data/state.json")
RUN_DIR = os.environ.get("KELLER_RUN", "/app/run")
HEARTBEAT = "/tmp/heartbeat"
WEB = os.environ.get("WEB_URL", "http://web:8000")
TSDB = os.environ.get("TSDB_URL", "http://victoriametrics:8428") + "/write"
FAN_DEF = {"rh_on": 55, "rh_off": 50, "dew_margin_k": 3, "dew_margin_off_k": 1.5, "min_temp_c": 12,
           "hot_on_c": 28, "hot_off_c": 26, "hot_margin_k": 2, "max_run_min": 60, "pause_min": 30,
           "min_run_min": 15, "manual_min": 60, "stop_min": 120}


def cfg():
    try:
        c = (yaml.safe_load(open("config/app.yaml")) or {}).get("keller") or {}
    except Exception:
        c = {}
    g = {"water": 17, "fan": 24, "pump": 23, **(c.get("gpio") or {})}
    return {"enabled": c.get("enabled", True), "gpio": g, "pump_enabled": bool(c.get("pump_enabled", False)),
            "debounce": c.get("water_debounce_s", 3), "fan": {**FAN_DEF, **(c.get("fan") or {})}}


def load_state():
    try:
        return json.load(open(STATE_FILE))
    except (OSError, ValueError):
        return {}


def save_state(s):
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        tmp = STATE_FILE + ".tmp"
        json.dump(s, open(tmp, "w"))
        os.replace(tmp, STATE_FILE)
    except OSError as e:
        log.error("Zustand nicht speicherbar: %s", e)


# ------------------------------------------------------------------ Datenbank (darf ausfallen)
class Db:
    def __init__(self):
        self.conn = None
        self.err_t = 0.0

    def _c(self):
        if self.conn is None:
            self.conn = pymysql.connect(host=os.environ.get("DB_HOST", "mariadb"), user=os.environ["MARIADB_USER"],
                                        password=os.environ["MARIADB_PASSWORD"], database=os.environ["MARIADB_DATABASE"],
                                        autocommit=True, connect_timeout=5, read_timeout=5, write_timeout=5)
            with self.conn.cursor() as cur:
                cur.execute("""CREATE TABLE IF NOT EXISTS control (
                    k VARCHAR(32) NOT NULL PRIMARY KEY, v TEXT NOT NULL, ts DATETIME(3) NOT NULL) ENGINE=InnoDB""")
        return self.conn

    def run(self, fn):
        try:
            with self._c().cursor() as cur:
                return fn(cur)
        except Exception as e:
            if time.time() - self.err_t > 60:      # nicht alle 3 s ins Protokoll
                log.warning("Datenbank: %s", e)
                self.err_t = time.time()
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None
            return None

    def commands(self):
        def q(cur):
            cur.execute("SELECT k, v FROM control WHERE k IN ('keller_cmd','keller_ack')")
            return {k: json.loads(v) for k, v in cur.fetchall()}
        return self.run(q) or {}

    def publish(self, metrics, status):
        units = {"temp": "°C", "humidity": "%", "pressure": "hPa", "dew_in": "°C", "dew_out": "°C",
                 "temp_out": "°C", "humidity_out": "%"}

        def q(cur):
            cur.executemany(
                "INSERT INTO latest (source, metric, value, unit, grp, ts) VALUES ('keller',%s,%s,%s,'keller',NOW(3)) "
                "ON DUPLICATE KEY UPDATE value=VALUES(value), unit=VALUES(unit), ts=VALUES(ts)",
                [(k, v, units.get(k)) for k, v in metrics.items() if v is not None])
            # Werte, die gerade fehlen (z. B. BME280 aus), nicht als alter Wert stehen lassen
            gone = [k for k, v in metrics.items() if v is None]
            if gone:
                cur.execute("DELETE FROM latest WHERE source='keller' AND metric IN (%s)" % ",".join(["%s"] * len(gone)), gone)
            cur.execute("INSERT INTO control (k, v, ts) VALUES ('keller_status',%s,NOW(3)) "
                        "ON DUPLICATE KEY UPDATE v=VALUES(v), ts=VALUES(ts)", (json.dumps(status),))
            return True
        return self.run(q)


# ------------------------------------------------------------------ MQTT / Home Assistant (darf ausfallen)
class Mqtt:
    def __init__(self):
        self.cmd = queue.Queue()
        self.c = None
        try:
            import paho.mqtt.client as mqtt
            self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="keller-steuerung")
            self.c.on_connect = self._on_connect
            self.c.on_message = lambda c, u, m: self.cmd.put((m.topic, m.payload.decode(errors="ignore")))
            self.c.connect_async(os.environ.get("MQTT_HOST", "mosquitto"), 1883)
            self.c.loop_start()
        except Exception as e:
            log.warning("MQTT nicht verfügbar: %s", e)

    def _on_connect(self, c, u, flags, rc, props=None):
        dev = {"identifiers": ["keller_steuerung"], "name": "Keller", "manufacturer": "keller-pi"}
        ent = [
            ("sensor", "temp", {"name": "Keller Temperatur", "unit_of_measurement": "°C", "device_class": "temperature", "state_class": "measurement"}),
            ("sensor", "humidity", {"name": "Keller Feuchte", "unit_of_measurement": "%", "device_class": "humidity", "state_class": "measurement"}),
            ("sensor", "pressure", {"name": "Keller Luftdruck", "unit_of_measurement": "hPa", "device_class": "pressure", "state_class": "measurement"}),
            ("binary_sensor", "water", {"name": "Keller Wasser", "device_class": "moisture", "payload_on": "1", "payload_off": "0"}),
            ("binary_sensor", "pump", {"name": "Gartenpumpe Strom", "device_class": "power", "payload_on": "1", "payload_off": "0"}),
            ("switch", "fan", {"name": "Kellerlüfter", "icon": "mdi:fan", "command_topic": "keller/steuerung/fan/set",
                               "payload_on": "1", "payload_off": "0", "state_on": "1", "state_off": "0"}),
            ("button", "ack", {"name": "Wasseralarm quittieren", "icon": "mdi:check", "command_topic": "keller/steuerung/ack"}),
        ]
        for comp, key, x in ent:
            x = {**x, "unique_id": f"keller_steuerung_{key}", "device": dev}
            if comp != "button":
                x["state_topic"] = f"keller/steuerung/{key}"
            c.publish(f"homeassistant/{comp}/keller_steuerung/{key}/config", json.dumps(x), retain=True)
        c.subscribe([("keller/steuerung/fan/set", 0), ("keller/steuerung/ack", 0)])

    def state(self, vals):
        if not self.c:
            return
        for k, v in vals.items():
            if v is not None:
                self.c.publish(f"keller/steuerung/{k}", v if isinstance(v, str) else round(v, 2), retain=True)


def tsdb(metrics):
    now = int(time.time() * 1e9)
    lines = [f"keller {k}={float(v)} {now}" for k, v in metrics.items() if v is not None]
    try:
        requests.post(TSDB, data="\n".join(lines).encode(), timeout=5).raise_for_status()
    except Exception as e:
        log.warning("VictoriaMetrics: %s", e)


def outside_weather():
    try:
        n = requests.get(f"{WEB}/api/weather", timeout=20).json().get("now") or {}
        if n.get("temp") is not None and n.get("humidity") is not None:
            return float(n["temp"]), float(n["humidity"])
    except Exception as e:
        log.warning("Außenwerte nicht abrufbar: %s", e)
    return None


# ------------------------------------------------------------------ Hauptschleife
def main():
    c = cfg()
    if not c["enabled"]:
        log.info("keller.enabled = false: nichts zu tun")
        while True:
            time.sleep(3600)
    g = c["gpio"]
    outs = [g["fan"]] + ([g["pump"]] if c["pump_enabled"] else [])
    gpio = hw.Gpio(g["water"], outs, chip=os.environ.get("GPIO_CHIP"))
    try:
        os.makedirs(RUN_DIR, exist_ok=True)
        json.dump({"outputs": outs, "pid": os.getpid()}, open(os.path.join(RUN_DIR, "keller-outputs.json"), "w"))
    except OSError:
        pass

    def stop(*_):
        gpio.all_off()
        log.info("Beendet, alle Relais aus")
        sys.exit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    bme, db, mq, push, fan = hw.BME280(), Db(), Mqtt(), notify.Notifier(), FanLogic()
    st = load_state()      # alarm, alarm_since, manual{mode,until}, cmd_ts, ack_ts
    st.setdefault("alarm", False)
    wet_since, checked = None, False
    inside, pres, bme_fail_since, outside, out_t, out_ok, bme_pushed = None, None, None, None, 0.0, 0.0, False
    last_slow, last_cmd, bme_err_logged, last_sig = 0.0, 0.0, False, None
    if st["alarm"]:
        log.warning("Wasseralarm aus dem letzten Lauf noch nicht quittiert: Pumpe bleibt gesperrt")

    while True:
        now = time.time()
        c = cfg()
        # 1) Wasser (jede Sekunde, entprellt)
        try:
            wet = gpio.wet()
        except Exception as e:
            log.error("Wasserfühler nicht lesbar: %s", e)
            wet = None
        if wet:
            wet_since = wet_since or now
            if not st["alarm"] and now - wet_since >= c["debounce"]:
                st.update(alarm=True, alarm_since=now)
                save_state(st)
                log.warning("WASSERALARM: Pumpe gesperrt")
                push.event("keller", "wasser", "rot", "Wasser im Keller! Gartenpumpe gesperrt",
                           "Keller ansehen. Die Pumpe bleibt aus, bis du den Alarm quittierst (Dashboard oder Home-App).")
        else:
            wet_since = None
        checked = checked or wet is not None

        # 2) Befehle: MQTT sofort, Datenbank alle 3 s
        cmds = []
        while not mq.cmd.empty():
            t, p = mq.cmd.get()
            cmds.append(("ack", now) if t.endswith("/ack") else ("fan", "1h" if p.strip() in ("1", "ON", "on") else "stop"))
        if now - last_cmd >= 3:
            last_cmd = now
            d = db.commands()
            k = d.get("keller_cmd")
            if k and k.get("ts", 0) > st.get("cmd_ts", 0):
                st["cmd_ts"] = k["ts"]
                cmds.append(("fan", k.get("action")))
            a = d.get("keller_ack")
            if a and a.get("ts", 0) > st.get("ack_ts", 0):
                st["ack_ts"] = a["ts"]
                cmds.append(("ack", a["ts"]))
        for kind, val in cmds:
            if kind == "ack":
                if st["alarm"] and not wet:
                    st.update(alarm=False, alarm_since=None)
                    log.info("Wasseralarm quittiert")
                    push.event("keller", "wasser", "rot", "Wasser im Keller", "", ended=True)
                elif wet:
                    log.info("Quittierung abgelehnt: Fühler ist noch nass")
            elif val == "1h":
                st["manual"] = {"mode": "on", "until": now + c["fan"]["manual_min"] * 60}
            elif val == "stop":
                st["manual"] = {"mode": "off", "until": now + c["fan"]["stop_min"] * 60}
            elif val == "auto":
                st["manual"] = None
            log.info("Befehl: %s %s", kind, val)
        if cmds:
            save_state(st)

        # 3) Langsam: BME280 alle 10 s, Wetter alle 5 min
        slow = now - last_slow >= 10
        if slow:
            last_slow = now
            try:
                t, rh, pres = bme.read()
                inside, bme_fail_since, bme_err_logged = (t, rh), None, False
            except Exception as e:
                if not bme_err_logged:
                    log.warning("BME280: %s", e)
                    bme_err_logged = True
                inside, pres = None, None
                bme_fail_since = bme_fail_since or now
                if now - bme_fail_since > 600 and not bme_pushed:
                    bme_pushed = True
                    push.event("keller", "bme280", "gelb", "Kellersensor (Feuchte/Temperatur) antwortet nicht",
                               "Kabel am BME280 prüfen. Der Lüfter läuft so lange nicht automatisch.")
            if bme_fail_since is None and bme_pushed:
                bme_pushed = False
                push.event("keller", "bme280", "gelb", "Kellersensor (Feuchte/Temperatur) antwortet nicht", "", ended=True)
            if now - out_t >= 300 or (outside is None and now - out_t >= 60):
                out_t = now
                w = outside_weather()
                if w:
                    outside, out_ok = w, now
                elif now - out_ok > 3600:
                    outside = None          # älter als 1 h: lieber keine Automatik als mit alten Werten

        # 4) Ausgänge
        man = st.get("manual")
        fan_on, why, auto = fan.decide(now, inside, outside, man, c["fan"])
        gpio.set(g["fan"], fan_on)
        pump_on = c["pump_enabled"] and checked and not st["alarm"]
        if c["pump_enabled"]:
            gpio.set(g["pump"], pump_on)
        open(HEARTBEAT, "w").write(str(int(now)))

        # 5) Speichern/Melden alle 10 s, bei Änderung (Lüfter, Pumpe, Alarm, Knopf) sofort
        sig = (fan_on, bool(pump_on), st["alarm"], bool(wet), json.dumps(man))
        if slow or sig != last_sig:
            last_sig = sig
            m = {"water_alarm": int(st["alarm"]), "water_wet": int(bool(wet)), "pump_locked": int(st["alarm"]),
                 "pump_on": int(bool(pump_on)), "fan_on": int(fan_on), "fan_auto": int(auto),
                 "sensor_ok": int(inside is not None),
                 "temp": inside[0] if inside else None, "humidity": inside[1] if inside else None, "pressure": pres,
                 "dew_in": round(dewpoint(*inside), 2) if inside else None,
                 "temp_out": outside[0] if outside else None, "humidity_out": outside[1] if outside else None,
                 "dew_out": round(dewpoint(*outside), 2) if outside else None}
            status = {"fan_reason": why, "manual": man if man and man.get("until", 0) > now else None,
                      "alarm_since": st.get("alarm_since"), "pump_enabled": c["pump_enabled"],
                      "pause_until": fan.pause_until if fan.pause_until > now else None, "ts": now,
                      "cfg": c["fan"]}
            db.publish(m, status)
            tsdb({k: v for k, v in m.items()})
            mq.state({"temp": m["temp"], "humidity": m["humidity"], "pressure": pres, "water": str(m["water_alarm"]),
                      "pump": str(m["pump_on"]), "fan": str(m["fan_on"])})
        time.sleep(1)


if __name__ == "__main__":
    main()
