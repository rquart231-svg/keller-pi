"""Push-Meldungen aufs Handy ueber Home Assistant (Companion-App), rein im Heimnetz.

Weg: Sammler -> HA-REST-API (127.0.0.1/host.docker.internal) -> notify.mobile_app_<handy>.
Ist das iPhone im WLAN und in der App "Lokaler Push" aktiv, schickt HA die Meldung ueber die
offene Verbindung im Heimnetz (kein Apple-Server, kein Internet noetig). Ausserhalb des WLANs
geht sie ueber Apples Push-Dienst (braucht Internet).

Zusaetzlich immer eine "persistent_notification" in HA (Glocke in der HA-Oberflaeche).
Einstellungen: config/app.yaml -> notify.
"""
import logging
import os
import threading
import time

import requests
import yaml

log = logging.getLogger("notify")
HA_URL = os.environ.get("HA_URL", "http://host.docker.internal:8123")
RANK = {"rot": 0, "gelb": 1, "info": 2}


def _cfg():
    try:
        return (yaml.safe_load(open("config/app.yaml")) or {}).get("notify") or {}
    except Exception:
        return {}


class Notifier:
    def __init__(self):
        self.token = os.environ.get("HA_TOKEN", "")
        self.sent = {}       # code -> Zeitpunkt der letzten Meldung (gegen Flattern)
        self.auto = (0, [])  # automatisch gefundene Handys (notify.mobile_app_*), 10 min gemerkt

    def _services(self, c):
        """Eingetragene Dienste, sonst alle Handys mit der HA-App (notify.mobile_app_*)."""
        if c.get("services"):
            return c["services"]
        t, svcs = self.auto
        if time.time() - t > 600:
            try:
                r = requests.get(f"{HA_URL}/api/services", timeout=8, headers={"Authorization": f"Bearer {self.token}"})
                r.raise_for_status()
                svcs = [n for d in r.json() if d["domain"] == "notify" for n in d["services"] if n.startswith("mobile_app_")]
                self.auto = (time.time(), svcs)
            except Exception as e:
                log.warning("Handys in HA nicht abrufbar: %s", e)
        return svcs

    def _call(self, service, data):
        r = requests.post(f"{HA_URL}/api/services/{service.replace('.', '/', 1)}", timeout=8, json=data,
                          headers={"Authorization": f"Bearer {self.token}"})
        r.raise_for_status()

    def event(self, source, code, level, text, todo, ended=False):
        """Neues oder beendetes Ereignis melden. Eigener Thread: blockiert den Modbus-Takt nicht."""
        threading.Thread(target=self._send, args=(source, code, level, text, todo, ended), daemon=True).start()

    def _send(self, source, code, level, text, todo, ended):
        c = _cfg()
        if not self.token or not c.get("enabled", True):
            return
        min_rank = RANK.get(c.get("min_level", "gelb"), 1)
        if RANK.get(level, 3) > min_rank:
            return
        key = f"{source}:{code}:{'ende' if ended else 'neu'}"
        now = time.time()
        if now - self.sent.get(key, 0) < c.get("repeat_min", 15) * 60:
            return            # gleiche Meldung kurz zuvor schon geschickt (Code flattert)
        self.sent[key] = now
        title = ("✅ Behoben: " if ended else "⛔ " if level == "rot" else "⚠️ ") + text
        msg = "" if ended else (todo or "")
        critical = (not ended) and level == "rot" and c.get("critical", True)
        for svc in self._services(c):
            data = {"title": title[:120], "message": msg or " ",
                    "data": {"url": c.get("open_url", "http://192.168.178.63/"), "tag": f"{source}-{code}",
                             "group": "keller"}}
            if critical:   # iOS: kritische Meldung, kommt auch bei Stumm/Fokus (einmalig in der App erlauben)
                data["data"]["push"] = {"sound": {"name": "default", "critical": 1, "volume": 1.0},
                                        "interruption-level": "critical"}
            elif not ended:
                data["data"]["push"] = {"interruption-level": "time-sensitive"}
            try:
                self._call(f"notify.{svc}", data)
            except Exception as e:
                log.warning("Push an %s fehlgeschlagen: %s", svc, e)
        try:
            nid = f"keller_{source}_{code}".replace(":", "_")
            if ended:
                self._call("persistent_notification.dismiss", {"notification_id": nid})
            else:
                self._call("persistent_notification.create",
                           {"notification_id": nid, "title": title[:120], "message": msg or text})
        except Exception as e:
            log.warning("HA-Benachrichtigung fehlgeschlagen: %s", e)
