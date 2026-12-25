# keller-pi

Zentrale Steuerung im Keller auf einem Raspberry Pi 4 (Raspberry Pi OS Lite 64-bit + Docker).

| Dienst | Zweck |
|---|---|
| `homeassistant` | Reolink RLC-510A, Govee/LED, Shelly, HomeKit-Bridge (ersetzt Homebridge) |
| `mariadb` | Historische Messwerte (MySQL-kompatibel) |
| `collector` | Eigenes Python-Tool: liest Quellen (Deye per Modbus RTU, später Shelly, Temperatur/Feuchte), schreibt in die DB und meldet per MQTT an Home Assistant. Einziger Prozess am RS485-Port. |
| `mosquitto` | MQTT-Broker zwischen Sammler und Home Assistant |
| `web` | Eigene responsive Web-App (FastAPI), für Safari auf dem iPhone („Zum Home-Bildschirm“) |
| `stimme` | Spricht den Tagesbericht („Volt“, `web/bericht.py`) auf Deutsch, lokal mit Piper, ohne Internet und ohne KI-Dienst |
| `caddy` | Webserver/Reverse-Proxy vor Web-App und Home Assistant |

Zugriff von außen nur per VPN (WireGuard in der Fritzbox), kein offener Port.

## Struktur

```
collector/          Python-Sammler, je Quelle ein Modul in collector/sources/
config/sources.yaml Welche Quellen aktiv sind, Register, Intervalle
db/schema.sql       Tabellen
web/                Web-App
scripts/backup.sh   Tägliches Backup (Cron)
docs/setup.md       Einrichtung Pi Schritt für Schritt
```

## Neue Quelle hinzufügen

1. Datei `collector/sources/<name>.py` mit Klasse, die `read()` → Liste von `(metric, value, unit)` liefert.
2. Eintrag in `config/sources.yaml`.
3. `docker compose up -d --build collector`.

## Anlage

Deye SUN-15K-SG05LP3-EU-SM2, 4 × Deye SE-G5.1 Pro-B (20,48 kWh), 26 × Trina 470 W (12,22 kWp).
Pi am WR-Port „Modbus“ (COM1) über Waveshare USB-RS485: Pin 1 B, Pin 2 A, Pin 3 GND.
**Nur lesen.** Schreibzugriff auf den 15K ist nicht belegt und wird erst nach Absprache getestet.
