"""Herzschlag und Selbstheilung des Sammlers.

Hintergrund (Nacht 10./11.12.2026): MariaDB wurde neu erstellt, der Sammler fing den Fehler je
Quelle ab und lief 10 Stunden im Fehlerzustand weiter, ohne Daten zu speichern.

Regel deshalb: Der Sammler meldet nach jedem ERFOLGREICHEN Speichern einen Herzschlag.
Bleibt MariaDB ("db") laenger als MAX_STALE Sekunden ohne Erfolg, beendet sich der Prozess hart.
Docker (restart: unless-stopped) startet ihn neu, alle Verbindungen werden frisch aufgebaut.
Lieber neu starten als still haengen.

VictoriaMetrics ("tsdb") fuehrt NICHT zum Neustart: dort puffert tsdb.Writer bis zu 200 000
Werte und liefert nach; ein Neustart wuerde diesen Puffer verwerfen. Ob VictoriaMetrics frische
Daten bekommt, prueft der Host-Watchdog (ops/keller-watchdog.sh).

In HEARTBEAT_FILE steht der Zeitpunkt des letzten erfolgreichen DB-Schreibens; daran haengt der
Docker-Healthcheck in docker-compose.yml.
"""
import logging
import os
import threading
import time

log = logging.getLogger("health")
HEARTBEAT_FILE = os.environ.get("HEARTBEAT_FILE", "/tmp/heartbeat")
MAX_STALE = int(os.environ.get("HEALTH_MAX_STALE", "300"))   # 5 min


class Health:
    def __init__(self, fatal=("db",), max_stale=MAX_STALE):
        self.fatal = fatal
        self.max_stale = max_stale
        start = time.time()
        self.last = {t: start for t in fatal}   # Anlaufzeit zaehlt als Schonfrist

    def beat(self, target):
        now = time.time()
        self.last[target] = now
        if target in self.fatal:
            try:
                with open(HEARTBEAT_FILE, "w") as f:
                    f.write(str(int(now)))
            except OSError as e:
                log.warning("Herzschlag-Datei nicht schreibbar: %s", e)

    def _watch(self):
        while True:
            time.sleep(30)
            now = time.time()
            stale = {t: int(now - self.last[t]) for t in self.fatal if now - self.last[t] > self.max_stale}
            if stale:
                log.error("Seit %s s ohne erfolgreiches Speichern, starte Sammler neu", stale)
                logging.shutdown()
                os._exit(3)   # hart beenden, Docker startet neu

    def start(self):
        threading.Thread(target=self._watch, daemon=True, name="health").start()
