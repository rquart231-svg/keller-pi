"""Veroeffentlicht Messwerte per MQTT mit Home-Assistant-Discovery.

Jede (Quelle, Messgroesse) erscheint in HA automatisch als Sensor, z. B. sensor.deye_battery_soc.
"""
import json
import os

import paho.mqtt.client as mqtt

DEVICE_CLASS = {"W": "power", "%": "battery", "V": "voltage", "Hz": "frequency",
                "kWh": "energy", "°C": "temperature"}


class Publisher:
    def __init__(self):
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="keller-collector")
        self.c.connect(os.environ.get("MQTT_HOST", "localhost"), 1883)
        self.c.loop_start()
        self.announced = set()

    def _announce(self, source, metric, unit):
        uid = f"{source}_{metric}"
        cfg = {
            "name": metric.replace("_", " "),
            "unique_id": f"keller_{uid}",
            "state_topic": f"keller/{source}/{metric}",
            "device": {"identifiers": [f"keller_{source}"], "name": source},
        }
        if unit:
            cfg["unit_of_measurement"] = unit
        if unit in DEVICE_CLASS:
            cfg["device_class"] = DEVICE_CLASS[unit]
            cfg["state_class"] = "total_increasing" if unit == "kWh" else "measurement"
        self.c.publish(f"homeassistant/sensor/keller/{uid}/config", json.dumps(cfg), retain=True)
        self.announced.add(uid)

    def publish(self, source, rows):
        for metric, value, unit in rows:
            if value is None:
                continue
            if f"{source}_{metric}" not in self.announced:
                self._announce(source, metric, unit)
            self.c.publish(f"keller/{source}/{metric}", round(value, 3), retain=True)
