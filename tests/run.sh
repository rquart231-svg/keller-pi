#!/usr/bin/env bash
# Alle automatischen Tests. Lokal:  pip install -r tests/requirements.txt && tests/run.sh
# Jeder Ordner läuft für sich, weil collector/, web/ und keller/ gleichnamige Module haben (control.py, notify.py ...).
# Die Tests gegen einen echten Langzeitspeicher brauchen TEST_VM_URL (in GitHub gesetzt), sonst werden sie übersprungen.
set -uo pipefail
cd "$(dirname "$0")/.."
rc=0
for d in statisch collector web keller ops stimme; do
  echo "== $d"
  python3 -m pytest -q -rs -p no:cacheprovider "tests/$d" "$@" || rc=1
done
exit $rc
