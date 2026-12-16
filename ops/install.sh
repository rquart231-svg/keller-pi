#!/bin/bash
# Richtet die Selbstheilung auf dem Host ein (einmalig, und nach Aenderungen in ops/ erneut).
# Aufruf: sudo ~/keller-pi/ops/install.sh      Auf dem Pi 5 nach dem Umstecken nicht noetig
# (liegt alles auf der SSD), schadet aber auch nicht.
set -euo pipefail
cd "$(dirname "$0")"
install -m 644 keller-watchdog.service keller-watchdog.timer /etc/systemd/system/
install -d /etc/systemd/system.conf.d /etc/systemd/journald.conf.d
install -m 644 systemd-watchdog.conf /etc/systemd/system.conf.d/keller-watchdog.conf
install -m 644 journald.conf /etc/systemd/journald.conf.d/keller.conf
systemctl daemon-reexec          # Hardware-Watchdog-Einstellung uebernehmen
systemctl restart systemd-journald
systemctl enable --now keller-watchdog.timer
systemctl list-timers keller-watchdog.timer --no-pager
echo "Fertig. Protokoll: journalctl -u keller-watchdog -f"
