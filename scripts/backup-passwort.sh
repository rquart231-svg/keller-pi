#!/usr/bin/env bash
# Legt das Passwort fuer die verschluesselte Backup-Kopie (OneDrive-Ordner am PC) fest.
# Das Passwort wird nur hier eingetippt und nirgends angezeigt oder protokolliert.
set -euo pipefail
DIR=/home/pi/.config/keller-backup
echo "Backup-Passwort festlegen (mindestens 12 Zeichen)."
echo "Bitte vorher in den Apple-Passwoertern speichern! Ohne Passwort ist das Backup nicht zu oeffnen."
while true; do
  read -r -s -p "Passwort: " P1; echo
  read -r -s -p "Nochmal:  " P2; echo
  if [ "$P1" != "$P2" ]; then echo "Stimmt nicht ueberein, bitte nochmal."; continue; fi
  if [ ${#P1} -lt 12 ]; then echo "Zu kurz (mindestens 12 Zeichen)."; continue; fi
  break
done
mkdir -p "$DIR"; chmod 700 "$DIR"
umask 077
printf '%s' "$P1" > "$DIR/pass"
unset P1 P2
echo "Fertig. Ab heute Nacht wird verschluesselt gesichert."
