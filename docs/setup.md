# Einrichtung Raspberry Pi 4

## 1. SD-Karte schreiben (Windows, Raspberry Pi Imager)

1. Gerät: Raspberry Pi 4 · OS: Raspberry Pi OS Lite (64-bit) · Speicher: die SD-Karte (Größe prüfen!).
2. Anpassen: Hostname `keller-pi`, Benutzer `pi` + eigenes Passwort, Zeitzone Europe/Berlin, Tastatur de.
   WLAN leer lassen (Pi hängt per LAN an der Fritzbox). SSH aktivieren.
3. Schreiben. Karte in den Pi, LAN + Strom anschließen.
4. In der Fritzbox dem Pi eine feste IP geben (Heimnetz → Netzwerk → Gerät → „Immer dieselbe IPv4-Adresse“).

## 2. Grundsystem

```bash
ssh pi@keller-pi.local
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y git unattended-upgrades ufw
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker pi        # danach neu anmelden
sudo ufw allow ssh && sudo ufw allow 80,443/tcp && sudo ufw allow 8123/tcp && sudo ufw enable
```

## 3. Projekt

```bash
git clone git@github.com:rquart231-svg/keller-pi.git && cd keller-pi
cp .env.example .env && nano .env    # Passwörter setzen
ls /dev/ttyUSB*                      # Waveshare muss als /dev/ttyUSB0 erscheinen
docker compose up -d
docker compose logs -f collector     # Deye-Werte prüfen
```

Home Assistant: `http://keller-pi.local:8123` → Integrationen Reolink, Govee (lokal), Shelly, HomeKit Bridge.
Web-App: `https://keller-pi.local` → in Safari „Teilen → Zum Home-Bildschirm“.

## 4. Backup

Cron-Zeilen aus dem Kopf von `scripts/backup.sh` nach `/etc/cron.d/keller-backup`. Außer Haus: rclone (offizielles .deb) mit Remotes `keller-onedrive` (OneDrive) und `keller-crypt` (crypt auf `keller-onedrive:Backups/Keller-Pi`) in `/root/.config/rclone/rclone.conf`. Schlüssel nie ins Repo. `scripts/backup-offsite-check.sh` warnt per Push, wenn 3 Tage kein Upload klappte.

## 5. Später

- Umzug auf USB-SSD (SD-Karte verschleißt durch die Datenbank).
- VPN: WireGuard in der Fritzbox für Zugriff von unterwegs.
- Deye-Datalogger in der Fritzbox vom Internet sperren, sobald die Werte im Pi stimmen.

## Zertifikatswarnung abschalten (eigene Zertifizierungsstelle)
Caddy erzeugt eine eigene lokale CA ("Caddy Local Authority"). Ihr Stammzertifikat gibt es unter
http://192.168.178.63/zertifikat (nur im Heimnetz).
- iPhone: Link in Safari öffnen → "Zulassen" → Einstellungen → "Profil geladen" → Installieren →
  Einstellungen → Allgemein → Info → Zertifikatsvertrauenseinstellungen → "Caddy Local Authority" einschalten.
- Windows: Datei öffnen → Zertifikat installieren → Lokaler Computer → "Vertrauenswürdige Stammzertifizierungsstellen".
Das Stammzertifikat gilt 10 Jahre; die Serverzertifikate erneuert Caddy selbst.
