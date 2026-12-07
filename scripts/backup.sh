#!/usr/bin/env bash
# Taegliches Backup: DB-Dump + Konfiguration. Cron (crontab -e):
#   30 3 * * * /home/pi/keller-pi/scripts/backup.sh >> /home/pi/keller-pi/backups/backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."
source .env
DEST=backups/$(date +%F)
mkdir -p "$DEST"
docker compose exec -T mariadb mariadb-dump -u root -p"$MARIADB_ROOT_PASSWORD" --single-transaction "$MARIADB_DATABASE" | gzip > "$DEST/keller.sql.gz"
tar czf "$DEST/config.tgz" config data/homeassistant --exclude='data/homeassistant/home-assistant_v2.db*'
find backups -maxdepth 1 -type d -mtime +14 -exec rm -rf {} +   # 14 Tage behalten
# Kopie ausser Haus (spaeter einrichten, z. B. rsync auf NAS/PC):
# rsync -a backups/ backup@nas:/keller-pi/
