"""Sammler: liest alle aktiven Quellen aus config/sources.yaml, schreibt in MariaDB
und meldet ausgewaehlte Werte per MQTT an Home Assistant.

Der Sammler ist der EINZIGE Prozess am RS485-Port. Home Assistant liest den Deye
nicht selbst, sondern bekommt die Werte ueber MQTT (sonst stoeren sich beide am Bus).

Speichern:
  - Tabelle latest:        jeder gelesene Wert sofort (fuer Live-Anzeige)
  - Tabelle measurements:  Verlauf, je Messgroesse hoechstens alle `history_every` Sekunden
"""
import logging
import os
import time
from datetime import datetime

import pymysql
import yaml

import mqtt
import sources

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("collector")


def db():
    return pymysql.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        user=os.environ["MARIADB_USER"], password=os.environ["MARIADB_PASSWORD"],
        database=os.environ["MARIADB_DATABASE"], autocommit=True,
    )


def migrate(conn):
    """Legt fehlende Tabellen an (schema.sql laeuft nur beim allerersten DB-Start)."""
    sql = open("db/schema.sql").read()
    with conn.cursor() as cur:
        for stmt in sql.split(";"):
            if "CREATE TABLE" in stmt:
                cur.execute(stmt)
        cur.execute("ALTER TABLE latest MODIFY grp VARCHAR(64) NULL")  # alte Installationen: war 32


def sync_events(conn, name, active):
    """Vergleicht aktive Codes mit offenen Ereignissen: neue eintragen, behobene schliessen."""
    with conn.cursor() as cur:
        cur.execute("SELECT id, code FROM events WHERE source=%s AND ended IS NULL", (name,))
        open_ = {code: i for i, code in cur.fetchall()}
        now = datetime.now()
        for code, (level, text, todo) in active.items():
            if code not in open_:
                log.warning("Ereignis %s: %s", name, text)
                cur.execute("INSERT INTO events (source, code, level, text, todo, started) VALUES (%s,%s,%s,%s,%s,%s)",
                            (name, code, level, text, todo, now))
        for code, i in open_.items():
            if code not in active:
                log.info("Ereignis beendet %s: %s", name, code)
                cur.execute("UPDATE events SET ended=%s WHERE id=%s", (now, i))


def main():
    cfg = yaml.safe_load(open("config/sources.yaml"))
    history_every = cfg.get("history_every", 60)
    scfg = cfg["sources"]
    active = {n: sources.load(n, c) for n, c in scfg.items() if c.get("enabled")}
    due = {n: 0.0 for n in active}
    last_hist = {}
    conn = db()
    migrate(conn)
    bus = mqtt.Publisher()
    log.info("Aktive Quellen: %s", ", ".join(active) or "keine")
    while True:
        now = time.time()
        for name, src in active.items():
            if now < due[name]:
                continue
            due[name] = now + scfg[name].get("interval", 60)
            try:
                rows = [r if len(r) == 4 else (*r, None) for r in src.read()]
                rows = [r for r in rows if r[1] is not None]
                if not rows:
                    continue
                ts = datetime.now()
                meta = getattr(src, "meta", {})
                hist = []
                for m, v, u, g in rows:
                    if meta.get(m, {}).get("history", True) is False:
                        continue
                    k = (name, m)
                    if now - last_hist.get(k, 0) >= history_every:
                        last_hist[k] = now
                        hist.append((ts, name, m, v, u))
                conn.ping()
                with conn.cursor() as cur:
                    cur.executemany(
                        "INSERT INTO latest (source, metric, value, unit, grp, ts) VALUES (%s,%s,%s,%s,%s,%s) "
                        "ON DUPLICATE KEY UPDATE value=VALUES(value), unit=VALUES(unit), grp=VALUES(grp), ts=VALUES(ts)",
                        [(name, m, v, u, g, ts) for m, v, u, g in rows],
                    )
                    if hist:
                        cur.executemany(
                            "INSERT INTO measurements (ts, source, metric, value, unit) VALUES (%s,%s,%s,%s,%s)", hist)
                ha_rows = [(m, v, u) for m, v, u, g in rows
                           if not meta or meta.get(m, {}).get("ha")]
                bus.publish(name, ha_rows)
                if getattr(src, "active", None) is not None:
                    sync_events(conn, name, src.active)
            except Exception as e:  # eine Quelle darf die anderen nicht stoppen
                log.warning("%s: %s", name, e)
        time.sleep(1)


if __name__ == "__main__":
    main()
