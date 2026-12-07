"""Sammler: liest alle aktiven Quellen aus config/sources.yaml und schreibt in MariaDB."""
import logging
import os
import time
from datetime import datetime

import pymysql
import yaml

import sources

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("collector")


def db():
    return pymysql.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        user=os.environ["MARIADB_USER"], password=os.environ["MARIADB_PASSWORD"],
        database=os.environ["MARIADB_DATABASE"], autocommit=True,
    )


def main():
    cfg = yaml.safe_load(open("config/sources.yaml"))["sources"]
    active = {n: sources.load(n, c) for n, c in cfg.items() if c.get("enabled")}
    due = {n: 0.0 for n in active}
    conn = db()
    log.info("Aktive Quellen: %s", ", ".join(active) or "keine")
    while True:
        now = time.time()
        for name, src in active.items():
            if now < due[name]:
                continue
            due[name] = now + cfg[name].get("interval", 60)
            try:
                rows = src.read()
                ts = datetime.now()
                conn.ping(reconnect=True)
                with conn.cursor() as cur:
                    cur.executemany(
                        "INSERT INTO measurements (ts, source, metric, value, unit) VALUES (%s,%s,%s,%s,%s)",
                        [(ts, name, m, v, u) for m, v, u in rows if v is not None],
                    )
            except Exception as e:  # eine Quelle darf die anderen nicht stoppen
                log.warning("%s: %s", name, e)
        time.sleep(1)


if __name__ == "__main__":
    main()
