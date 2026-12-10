#!/usr/bin/env bash
# Taegliches Backup: DB-Dump + Konfiguration (+ .env) + Langzeitmesswerte, danach verschluesselte Kopie fuer OneDrive.
# Als root, weil data/homeassistant root gehoert.
# /etc/cron.d/keller-backup:
#   30 3 * * * root /home/pi/keller-pi/scripts/backup.sh >> /home/pi/keller-pi/backups/backup.log 2>&1
# Ausser Haus: verschluesseltes 7z (AES-256, auch Dateinamen) in backups/cloud/. Der PC holt es jede Nacht/morgens
# per Aufgabenplanung (backup-pull.ps1) in seinen OneDrive-Ordner, OneDrive laedt es hoch. Keine Cloud-Anmeldung am Pi.
# Passwort: scripts/backup-passwort.sh -> /home/pi/.config/keller-backup/pass
# Wiederherstellen ohne Pi: Datei aus OneDrive laden, mit 7-Zip und Passwort oeffnen.
set -euo pipefail
cd "$(dirname "$0")/.."
source .env
PASSF=/home/pi/.config/keller-backup/pass
CLOUD_DIR=backups/cloud
CLOUD_KEEP_DAYS=7        # auf dem Pi; im OneDrive haelt der PC 30 Tage
PULL_WARN_DAYS=3         # so lange darf der PC nichts abgeholt haben, dann Push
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
find backups -maxdepth 1 -type d -name '20*' -mtime +14 -exec rm -rf {} +   # 14 Tage lokal behalten
echo "lokal ok: $(du -sh "$DEST" | cut -f1)"

# Kopie ausser Haus: ein verschluesseltes 7z je Tag, der PC holt es ab
if [ -s "$PASSF" ]; then
  mkdir -p "$CLOUD_DIR"
  OUT="$CLOUD_DIR/keller-pi-$(basename "$DEST").7z"
  rm -f "$OUT"
  7z a -t7z -mhe=on -mx=1 -bd -bso0 -p"$(cat "$PASSF")" "$OUT" "./$DEST" >/dev/null
  7z t -bd -bso0 -p"$(cat "$PASSF")" "$OUT" >/dev/null      # Probe: laesst sich mit dem Passwort oeffnen
  chown pi:pi "$CLOUD_DIR" "$OUT"
  find "$CLOUD_DIR" -name 'keller-pi-*.7z' -mtime +"$CLOUD_KEEP_DAYS" -delete
  echo "verschluesselt ok: $(du -sh "$OUT" | cut -f1)"
  # Abholung durch den PC ueberwachen (backup-pull.ps1 setzt .last_pull)
  if [ -f "$CLOUD_DIR/.last_pull" ] && [ -n "$(find "$CLOUD_DIR/.last_pull" -mtime +"$PULL_WARN_DAYS")" ]; then
    push "Backup: Der PC hat seit über $PULL_WARN_DAYS Tagen nichts in OneDrive abgeholt. Bitte PC einschalten."
  fi
else
  push "Backup: Verschlüsselte Kopie ist nicht eingerichtet (kein Backup-Passwort gesetzt)."
fi
echo "=== $(date '+%F %T') fertig"
