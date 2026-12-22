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
import threading
import time
from datetime import datetime

import pymysql
import yaml

import control
import health as health_mod
import mqtt
import notify
import sources
import tsdb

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


PUSH = notify.Notifier()


def sync_events(conn, name, active):
    """Vergleicht aktive Codes mit offenen Ereignissen: neue eintragen, behobene schliessen, beides pushen."""
    with conn.cursor() as cur:
        cur.execute("SELECT id, code, level, text FROM events WHERE source=%s AND ended IS NULL", (name,))
        rows = cur.fetchall()
        open_ = {code: i for i, code, _, _ in rows}
        info = {code: (lv, tx) for _, code, lv, tx in rows}
        now = datetime.now()
        for code, (level, text, todo) in active.items():
            if code not in open_:
                log.warning("Ereignis %s: %s", name, text)
                cur.execute("INSERT INTO events (source, code, level, text, todo, started) VALUES (%s,%s,%s,%s,%s,%s)",
                            (name, code, level, text[:255], (todo or "")[:255], now))
                PUSH.event(name, code, level, text, todo)
        for code, i in open_.items():
            if code not in active:
                log.info("Ereignis beendet %s: %s", name, code)
                cur.execute("UPDATE events SET ended=%s WHERE id=%s", (now, i))
                lv, tx = info[code]
                PUSH.event(name, code, lv, tx, None, ended=True)


def series_worker(name, src, interval):
    """Eigener Thread fuer Internet-Quellen (Boersenpreis, Strommix): blockiert den Modbus-Takt nicht."""
    writer = tsdb.Writer()
    conn = None
    while True:
        try:
            pts = src.series()
            for m, t, v, u in pts:
                writer.add_market(name, m, v, t, u)
            writer.flush()
            latest = {}
            for m, t, v, u in pts:   # juengster Wert bis jetzt je Metrik fuer die Live-Anzeige
                if t <= time.time() and (m not in latest or t > latest[m][0]):
                    latest[m] = (t, v, u)
            if conn is None:
                conn = db()
            conn.ping(reconnect=True)
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO latest (source, metric, value, unit, grp, ts) VALUES (%s,%s,%s,%s,%s,FROM_UNIXTIME(%s)) "
                    "ON DUPLICATE KEY UPDATE value=VALUES(value), unit=VALUES(unit), ts=VALUES(ts)",
                    [(name, m, v, u, name, t) for m, (t, v, u) in latest.items()])
        except Exception as e:
            log.warning("%s: %s", name, e)
            conn = None
        time.sleep(interval)


def cleanup_worker(keep_days):
    """Nachts alte Minutenwerte aus MariaDB loeschen (Nutzerentscheid 21.12.2026: 90 Tage behalten).
    Alle Werte liegen dauerhaft in VictoriaMetrics; MariaDB-Verlauf nutzt nur /api/history und die Akku-Vollladeregel.
    Kleine Haeppchen mit Pausen, eigene Verbindung, damit Sammler und Pi nicht ausgebremst werden."""
    done = None
    while True:
        try:
            now = datetime.now()
            if 2 <= now.hour < 3 and done != now.date():
                c = db()
                total = 0
                try:
                    while True:
                        with c.cursor() as cur:
                            n = cur.execute("DELETE FROM measurements WHERE ts < NOW() - INTERVAL %s DAY LIMIT 5000",
                                            (keep_days,))
                        c.commit()
                        total += n
                        if n < 5000:
                            break
                        time.sleep(1)
                finally:
                    c.close()
                done = now.date()
                log.info("Aufraeumen: %s alte Verlaufszeilen geloescht (behalten: %s Tage)", total, keep_days)
        except Exception as e:
            log.warning("Aufraeumen: %s", e)
        time.sleep(300)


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
    ctl = control.Controller()
    ts_db = tsdb.Writer()
    for n in [n for n, src in active.items() if hasattr(src, "series")]:
        threading.Thread(target=series_worker, args=(n, active.pop(n), scfg[n].get("interval", 900)),
                         daemon=True, name=n).start()
    keep = cfg.get("history_keep_days", 90)
    if keep:
        threading.Thread(target=cleanup_worker, args=(int(keep),), daemon=True, name="aufraeumen").start()
    log.info("Aktive Quellen: %s", ", ".join(n for n in scfg if scfg[n].get("enabled")) or "keine")
    health = health_mod.Health()
    if active:   # nur wenn es Takt-Quellen gibt (sonst gaebe es nie einen Herzschlag)
        health.start()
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
                for m, v, u, g in rows:   # Langzeitspeicher: jeder Wert, ohne Ausduennung
                    ts_db.add(name, m, v)
                if ts_db.flush():
                    health.beat("tsdb")
                meta = getattr(src, "meta", {})
                hist = []
                for m, v, u, g in rows:
                    if meta.get(m, {}).get("history", True) is False:
                        continue
                    k = (name, m)
                    if now - last_hist.get(k, 0) >= history_every:
                        last_hist[k] = now
                        hist.append((ts, name, m, v, u))
                conn.ping(reconnect=True)
                with conn.cursor() as cur:
                    cur.executemany(
                        "INSERT INTO latest (source, metric, value, unit, grp, ts) VALUES (%s,%s,%s,%s,%s,%s) "
                        "ON DUPLICATE KEY UPDATE value=VALUES(value), unit=VALUES(unit), grp=VALUES(grp), ts=VALUES(ts)",
                        [(name, m, v, u, g, ts) for m, v, u, g in rows],
                    )
                    if hist:
                        cur.executemany(
                            "INSERT INTO measurements (ts, source, metric, value, unit) VALUES (%s,%s,%s,%s,%s)", hist)
                health.beat("db")
                ha_rows = [(m, v, u) for m, v, u, g in rows
                           if not meta or meta.get(m, {}).get("ha")]
                bus.publish(name, ha_rows)
                if getattr(src, "active", None) is not None:
                    sync_events(conn, name, src.active)
                if name == "deye":
                    try:
                        ctl.tick(conn, src)   # Akku-Steuerung (schreibt nur bei control.mode = aktiv)
                    except Exception as e:
                        log.warning("Steuerung: %s", e)
            except Exception as e:  # eine Quelle darf die anderen nicht stoppen
                log.warning("%s: %s", name, e)
        time.sleep(max(0.05, 1 - (time.time() % 1)))   # im Sekundentakt


if __name__ == "__main__":
    main()
