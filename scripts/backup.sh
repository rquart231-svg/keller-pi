#!/usr/bin/env bash
# Taegliches Backup: DB-Dump + Konfiguration (+ .env) + Langzeitmesswerte, danach verschluesselte Kopie nach OneDrive.
# Als root, weil data/homeassistant root gehoert.
# /etc/cron.d/keller-backup:
#   30 3 * * * root /home/pi/keller-pi/scripts/backup.sh >> /home/pi/keller-pi/backups/backup.log 2>&1
#   0 9 * * * root /home/pi/keller-pi/scripts/backup-offsite-check.sh >> /home/pi/keller-pi/backups/backup.log 2>&1
# Ausser Haus: rclone crypt direkt vom Pi nach OneDrive Backups/Keller-Pi/<Datum>/ (siehe Block unten).
# Wiederherstellen ohne Pi: rclone mit Remote crypt (Passwort aus C:\Users\reneq\keller-pi-backup-schluessel.txt).
set -euo pipefail
cd "$(dirname "$0")/.."
source .env
echo "=== $(date '+%F %T') Backup startet"

# Push aufs Handy ueber Home Assistant (wie collector/notify.py), plus Glocke in HA
push() {
  local msg="$1" ha="http://127.0.0.1:8123"
  local svcs
  svcs=$(curl -s -m 8 -H "Authorization: Bearer $HA_TOKEN" "$ha/api/services" |
    python3 -c 'import json,sys;print(" ".join(s for d in json.load(sys.stdin) if d["domain"]=="notify" for s in d["services"] if s.startswith("mobile_app_")))' 2>/dev/null || true)
  local body
  body=$(python3 -c 'import json,sys;print(json.dumps({"title":"Keller-Pi Backup","message":sys.argv[1]}))' "$msg")
  for s in $svcs; do
    curl -s -m 8 -o /dev/null -X POST -H "Authorization: Bearer $HA_TOKEN" -H "Content-Type: application/json" -d "$body" "$ha/api/services/notify/$s" || true
  done
  curl -s -m 8 -o /dev/null -X POST -H "Authorization: Bearer $HA_TOKEN" -H "Content-Type: application/json" -d "$body" "$ha/api/services/persistent_notification/create" || true
}
trap 'push "Backup fehlgeschlagen (Zeile $LINENO). Details: backups/backup.log"; echo "FEHLER Zeile $LINENO"' ERR

DEST=backups/$(date +%F)
mkdir -p "$DEST"
docker compose exec -T mariadb mariadb-dump -u root -p"$MARIADB_ROOT_PASSWORD" --single-transaction "$MARIADB_DATABASE" | gzip > "$DEST/keller.sql.gz"
tar czf "$DEST/config.tgz" --exclude='data/homeassistant/home-assistant_v2.db*' config data/homeassistant .env
# Langzeitspeicher: konsistenter Snapshot von VictoriaMetrics, dann packen und Snapshot wieder loeschen
SNAP=$(curl -s -X POST http://127.0.0.1:8428/snapshot/create | sed -n 's/.*"snapshot":"\([^"]*\)".*/\1/p')
if [ -n "$SNAP" ]; then
  tar czhf "$DEST/victoriametrics.tgz" -C data/victoriametrics/snapshots "$SNAP"   # -h: Snapshot besteht aus Symlinks
  curl -s -X POST "http://127.0.0.1:8428/snapshot/delete?snapshot=$SNAP" > /dev/null
else
  push "Backup: Snapshot der Langzeitmesswerte fehlgeschlagen, Rest ist gesichert."
fi
# Boersen-Tool (Finanz-App, ~/boersen-tool): SQLite-Datenbanken per Online-Backup-API konsistent kopieren
# (laeuft weiter, kein Stoppen noetig), dazu die uebrigen Dateien aus data/. Auf OneDrive nur 7 Tage (ca. 90 MB/Tag).
BT=/home/pi/boersen-tool
if [ -d "$BT/data" ]; then
  BTTMP=$(mktemp -d)
  mkdir -p "$BTTMP/data"
  for db in "$BT"/data/*.db; do
    [ -e "$db" ] || continue
    python3 -c 'import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()' "$db" "$BTTMP/data/$(basename "$db")"
  done
  tar cf - -C "$BT" --exclude='data/*.db' --exclude='data/*.db-wal' --exclude='data/*.db-shm' data docker-compose.yml | tar xf - -C "$BTTMP"
  tar czf "$DEST/boersen-tool.tgz" -C "$BTTMP" .
  rm -rf "$BTTMP"
else
  push "Backup: Ordner $BT/data fehlt, Boersen-Tool nicht gesichert."
fi
find backups -maxdepth 1 -type d -name '20*' -mtime +14 -exec rm -rf {} +   # 14 Tage lokal behalten
echo "lokal ok: $(du -sh "$DEST" | cut -f1)"

# Kopie ausser Haus, direkt vom Pi: rclone crypt nach OneDrive Backups/Keller-Pi/<Datum>/ (Inhalte
# verschluesselt als .bin, Dateinamen lesbar). Konfig: /root/.config/rclone/rclone.conf (Remotes keller-onedrive,
# keller-crypt). Schluessel liegt nur auf dem Pi (Konfig) und am PC in C:\Users\reneq\keller-pi-backup-schluessel.txt.
# Fehler brechen das Script nicht ab; scripts/backup-offsite-check.sh warnt um 9:00, wenn 3 Tage nichts hochging.
RCLONE=(rclone --config /root/.config/rclone/rclone.conf)
OFFSITE_KEEP=14d         # OneDrive hat nur 5 GB (4,3 GB frei), daher 14 statt 30 Tage
OFFSITE_OK=/var/lib/keller-backup/offsite-ok
mkdir -p "$(dirname "$OFFSITE_OK")"
t0=$(date +%s)
if "${RCLONE[@]}" copy "$DEST" "keller-crypt:$(basename "$DEST")" --retries 5 --low-level-retries 20 --stats-one-line -v; then
  "${RCLONE[@]}" delete keller-crypt: --min-age "$OFFSITE_KEEP" -v || echo "WARNUNG: Alt-Loeschen auf OneDrive fehlgeschlagen"
  "${RCLONE[@]}" delete keller-crypt: --include "boersen-tool.tgz" --min-age 7d -v || echo "WARNUNG: Alt-Loeschen Boersen-Tool fehlgeschlagen"
  "${RCLONE[@]}" rmdirs keller-crypt: --leave-root || echo "WARNUNG: rmdirs auf OneDrive fehlgeschlagen"
  date +%s > "$OFFSITE_OK"
  echo "OneDrive ok: $(du -sh "$DEST" | cut -f1) in $(( $(date +%s) - t0 )) s"
else
  echo "FEHLER: Upload nach OneDrive fehlgeschlagen (rclone rc=$?), naechster Versuch morgen"
fi
echo "=== $(date '+%F %T') fertig"
