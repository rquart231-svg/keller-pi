#!/usr/bin/env bash
# Taegliches Backup: DB-Dump + Konfiguration (+ .env). Als root, weil data/homeassistant root gehoert.
# /etc/cron.d/keller-backup:
#   30 3 * * * root /home/pi/keller-pi/scripts/backup.sh >> /home/pi/keller-pi/backups/backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."
source .env
DEST=backups/$(date +%F)
mkdir -p "$DEST"
docker compose exec -T mariadb mariadb-dump -u root -p"$MARIADB_ROOT_PASSWORD" --single-transaction "$MARIADB_DATABASE" | gzip > "$DEST/keller.sql.gz"
tar czf "$DEST/config.tgz" --exclude='data/homeassistant/home-assistant_v2.db*' config data/homeassistant .env
# Langzeitspeicher: konsistenter Snapshot von VictoriaMetrics, dann packen und Snapshot wieder loeschen
SNAP=$(curl -s -X POST http://127.0.0.1:8428/snapshot/create | sed -n 's/.*"snapshot":"\([^"]*\)".*/\1/p')
if [ -n "$SNAP" ]; then
  tar czhf "$DEST/victoriametrics.tgz" -C data/victoriametrics/snapshots "$SNAP"   # -h: Snapshot besteht aus Symlinks
  curl -s -X POST "http://127.0.0.1:8428/snapshot/delete?snapshot=$SNAP" > /dev/null
fi
find backups -maxdepth 1 -type d -mtime +14 -exec rm -rf {} +   # 14 Tage behalten
# Kopie ausser Haus (spaeter einrichten, z. B. rsync auf NAS/PC):
# rsync -a backups/ backup@nas:/keller-pi/
