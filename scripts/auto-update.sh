#!/usr/bin/env bash
# Holt neue Staende von GitHub (origin/main) und spielt sie ein. Laeuft jede Minute per /etc/cron.d/keller-auto-update.
#   --cron   einspielen, wenn es etwas Neues gibt (sonst still)
#   --check  Trockenlauf: sagt nur, was passieren wuerde (holt lediglich origin/main)
# Ablauf: nur Fast-Forward, Waechter pausieren, bauen/starten, Gesundheit pruefen, sonst zurueck auf den alten Stand.
# Ein fehlgeschlagener Stand wird gemerkt und nicht erneut versucht; erst ein neuer Commit auf main zaehlt wieder.
# Protokoll: journalctl -t keller-auto-update      Anhalten: sudo touch /var/lib/keller-watchdog/pause
# Gibt nie Schluessel aus.
set -u

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Die KELLER_AU_*-Variablen sind nur fuer Tests in einer Wegwerf-Kopie gedacht.
STATE="${KELLER_AU_STATE:-/var/lib/keller-auto-update}"
LOCK="${KELLER_AU_LOCK:-/run/lock/keller-auto-update.lock}"
PAUSE="${KELLER_AU_PAUSE:-/var/lib/keller-watchdog/pause}"
WARTEN="${KELLER_AU_WARTEN:-180}"
MARKE="keller-auto-update"
MODUS="${1:-}"

log() {
  logger -t keller-auto-update -- "$*"
  if [ "$MODUS" = "--check" ]; then echo "$*"; fi
}

# Push ueber Home Assistant (gleicher Weg wie backup-offsite-check.sh), plus Glocke in HA.
# In einer Subshell, damit nichts aus .env in docker compose landet; Token nicht in der Prozessliste.
push() (
  log "$1"
  cd "$REPO" && [ -r .env ] || exit 0
  set +u; source ./.env; set -u
  ha="http://127.0.0.1:8123"
  kopf() { printf 'Authorization: Bearer %s\nContent-Type: application/json\n' "${HA_TOKEN:-}"; }
  body=$(python3 -c 'import json,sys;print(json.dumps({"title":"Keller-Pi Update","message":sys.argv[1]}))' "$1")
  svcs=$(curl -s -m 8 -H @<(kopf) "$ha/api/services" |
    python3 -c 'import json,sys;print(" ".join(s for d in json.load(sys.stdin) if d["domain"]=="notify" for s in d["services"] if s.startswith("mobile_app_")))' 2>/dev/null)
  for s in $svcs; do
    curl -s -m 8 -o /dev/null -X POST -H @<(kopf) -d "$body" "$ha/api/services/notify/$s"
  done
  curl -s -m 8 -o /dev/null -X POST -H @<(kopf) -d "$body" "$ha/api/services/persistent_notification/create"
  exit 0
)

kurz() { git log -1 --format='%h %s' "$1"; }

pause_weg() { sudo rm -f "$PAUSE"; }

http_ok() { [ "$(curl -s -o /dev/null -m 20 -w '%{http_code}' "http://localhost$1")" = "200" ]; }

# Alle Dienste laufen (und sind healthy, falls sie einen Healthcheck haben), Startseite und API antworten
gesund() {
  local soll ist
  soll=$(docker compose config --services 2>/dev/null | sort)
  ist=$(docker compose ps --format '{{.Service}} {{.State}} {{.Health}}' 2>/dev/null |
    awk '$2=="running" && ($3=="" || $3=="healthy") {print $1}' | sort)
  [ -n "$soll" ] && [ "$soll" = "$ist" ] && http_ok / && http_ok /api/summary
}

warte_gesund() {
  local ende=$(( SECONDS + WARTEN ))
  while ! gesund; do
    [ "$SECONDS" -ge "$ende" ] && return 1
    sleep 5
  done
}

# compose erstellt nur geaenderte Container neu
starten() {
  timeout 1800 docker compose up -d --build 2>&1 | tail -20 | logger -t keller-auto-update
  return "${PIPESTATUS[0]}"
}

# zurueck <alt> <neu> <grund>: erst merken (kein Endlos-Versuch), dann alten Stand wieder starten
zurueck() {
  echo "$2" > "$STATE/failed"
  local was; was=$(kurz "$2")
  if git checkout -q -B main "$1" && starten && warte_gesund; then
    push "Einspielen fehlgeschlagen, alter Stand wieder aktiv: $was ($3)"
  else
    push "Einspielen fehlgeschlagen und alter Stand NICHT gesund, bitte nachsehen: $was ($3)"
  fi
  rm -f "$STATE/laufend"
}

blockiert() {
  if [ "$MODUS" = "--check" ]; then log "Einspielen blockiert: $1"; exit 0; fi
  [ "$(cat "$STATE/blocked" 2>/dev/null)" = "$NEU" ] && exit 0
  echo "$NEU" > "$STATE/blocked"
  push "Einspielen blockiert: $1"
  exit 0
}

pausieren() {
  trap pause_weg EXIT
  trap 'exit 143' TERM INT HUP
  echo "$MARKE" | sudo tee "$PAUSE" >/dev/null
}

# Als Funktion, damit bash das Skript ganz gelesen hat, bevor git checkout es austauscht
main() {
  case "$MODUS" in --cron|--check) ;; *) echo "Aufruf: $0 --cron | --check" >&2; exit 64 ;; esac
  cd "$REPO" || exit 1
  exec 9>"$LOCK" || exit 1
  flock -n 9 || { [ "$MODUS" = "--check" ] && echo "Ein anderer Lauf ist aktiv"; exit 0; }

  if [ -e "$PAUSE" ]; then
    if [ "$MODUS" = "--cron" ] && [ "$(cat "$PAUSE" 2>/dev/null)" = "$MARKE" ]; then
      pause_weg   # Rest eines abgebrochenen eigenen Laufs (wir halten die Sperre)
    else
      [ "$MODUS" = "--check" ] && echo "Pause aktiv (Wartung), nichts zu tun"
      exit 0
    fi
  fi

  # Pi waehrend des Einspielens neu gestartet: nicht noch einmal versuchen, sondern zurueck
  if [ "$MODUS" = "--cron" ] && [ -s "$STATE/laufend" ]; then
    read -r ALT NEU < "$STATE/laufend"
    pausieren
    zurueck "$ALT" "$NEU" "Lauf wurde unterbrochen"
    exit 0
  fi

  timeout 50 git fetch -q origin main 2>/dev/null || { [ "$MODUS" = "--check" ] && echo "GitHub nicht erreichbar"; exit 0; }
  NEU=$(git rev-parse origin/main) || exit 1
  ALT=$(git rev-parse HEAD) || exit 1

  if git merge-base --is-ancestor "$NEU" "$ALT"; then
    [ "$MODUS" = "--check" ] && echo "nichts Neues (origin/main $(git rev-parse --short "$NEU"), HEAD $(git rev-parse --short "$ALT"))"
    exit 0
  fi
  if [ "$(cat "$STATE/failed" 2>/dev/null)" = "$NEU" ]; then
    [ "$MODUS" = "--check" ] && echo "Stand $(git rev-parse --short "$NEU") ist schon einmal fehlgeschlagen, warte auf neuen Commit"
    exit 0
  fi
  git merge-base --is-ancestor "$ALT" "$NEU" || blockiert "Pi und main sind auseinandergelaufen ($(kurz "$NEU"))"
  [ -z "$(git status --porcelain --untracked-files=no)" ] || blockiert "geänderte Dateien auf dem Pi ($(kurz "$NEU"))"

  if [ "$MODUS" = "--check" ]; then echo "würde einspielen: $(kurz "$NEU")"; exit 0; fi

  log "Spiele ein: $(kurz "$NEU") (vorher $(kurz "$ALT"))"
  echo "$ALT $NEU" > "$STATE/laufend" || exit 1
  pausieren
  local grund=""
  if ! git checkout -q -B main "$NEU"; then grund="git checkout"
  elif ! starten; then grund="Bauen/Starten"
  elif ! warte_gesund; then grund="nach ${WARTEN} s nicht gesund"
  fi
  if [ -n "$grund" ]; then zurueck "$ALT" "$NEU" "$grund"; exit 1; fi
  rm -f "$STATE/failed" "$STATE/blocked" "$STATE/laufend"
  push "Eingespielt: $(kurz "$NEU")"
  exit 0
}

main
