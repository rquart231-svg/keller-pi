#!/usr/bin/env bash
# Taeglich 9:00 (/etc/cron.d/keller-backup): Push aufs Handy, wenn die direkte OneDrive-Kopie (rclone, backup.sh)
# seit 3 Tagen nicht geklappt hat. backup.sh schreibt bei Erfolg die Unix-Zeit nach /var/lib/keller-backup/offsite-ok.
set -uo pipefail
cd "$(dirname "$0")/.."
source .env
OK_FILE=/var/lib/keller-backup/offsite-ok
WARN_DAYS=3

# Push ueber Home Assistant (gleicher Weg wie backup.sh / collector/notify.py), plus Glocke in HA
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

ts=$(cat "$OK_FILE" 2>/dev/null || echo 0)
case "$ts" in ''|*[!0-9]*) ts=0 ;; esac
age=$(( $(date +%s) - ts ))
if [ "$age" -gt $(( WARN_DAYS * 86400 )) ]; then
  echo "$(date '+%F %T') Offsite-Pruefung: letzte OneDrive-Kopie vor $(( age / 3600 )) h -> Push"
  push "Backup außer Haus seit $WARN_DAYS Tagen nicht gelaufen (OneDrive, rclone). Details: backups/backup.log"
else
  echo "$(date '+%F %T') Offsite-Pruefung ok: letzte OneDrive-Kopie vor $(( age / 3600 )) h"
fi
