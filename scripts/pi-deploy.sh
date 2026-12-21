#!/usr/bin/env bash
# Einspielen der Web-Oberflaeche in EINEM Aufruf (weniger Freigabe-Abfragen am PC).
# Aufruf vom PC aus:
#   ssh pi@192.168.178.63 'cd ~/keller-pi && git fetch -q origin claude/project-thread-v9v3tc && git show FETCH_HEAD:scripts/pi-deploy.sh | bash -s -- <ziel-commit>'
# Schritte: Stand pruefen (nur Fast-Forward, nie reset), Waechter pausieren, web neu bauen, Waechter wieder an,
# Stichprobe der wichtigsten Adressen. Gibt keine Schluessel aus.
set -u
ZIEL="${1:?Ziel-Commit fehlt}"
BRANCH="${BRANCH:-claude/project-thread-v9v3tc}"
DIENSTE="${2:-web}"   # z. B. "web collector"; --no-deps, damit mariadb nicht neu erstellt wird
cd ~/keller-pi || exit 1
echo "== Stand vorher: $(git log --oneline -1)"
git status --short | head -5
git fetch -q origin "$BRANCH" || { echo "FEHLER: fetch"; exit 1; }
if ! git merge-base --is-ancestor HEAD FETCH_HEAD; then echo "ABBRUCH: kein Fast-Forward moeglich"; exit 2; fi
if ! git merge-base --is-ancestor "$ZIEL" FETCH_HEAD; then echo "ABBRUCH: $ZIEL nicht im Branch"; exit 2; fi
sudo touch /var/lib/keller-watchdog/pause
trap 'sudo rm -f /var/lib/keller-watchdog/pause' EXIT
git merge -q --ff-only "$ZIEL" || { echo "ABBRUCH: merge"; exit 3; }
echo "== Stand nachher: $(git log --oneline -1)"
docker compose up -d --build --no-deps $DIENSTE 2>&1 | tail -3
sleep 25
echo "== Messung (zweimal)"
for run in 1 2; do
  for u in / /api/summary /api/grid/flows /api/mix /api/records /api/year /api/grid/warn /api/grid/health; do
    curl -s -o /dev/null -w "%{http_code} %{time_total}s $u\n" --max-time 60 "localhost$u"
  done
done
echo "== Version: $(curl -s localhost/ | grep -o 'netz.js?v=[0-9]*' | head -1)"
echo "== Fehler im Log:"; docker compose logs --since 2m $DIENSTE 2>&1 | grep -iE "error|traceback" | tail -10 || true
echo "== Last: $(uptime)"
echo "Rueckweg: git reset --hard <Stand vorher> && docker compose up -d --build web"
