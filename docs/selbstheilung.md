# Selbstheilung Keller-Pi

Anlass: In der Nacht 10./11.12.2026 wurde MariaDB um 23:42 neu erstellt (`docker compose up`
nach einer `.env`-Aenderung). Der Sammler fing den Fehler je Quelle ab und lief 10 Stunden
weiter, ohne etwas zu speichern. Grundsatz seitdem: **lieber neu starten als still haengen**.

## Ebenen (von innen nach aussen)

| Ebene | Was | Wo |
|---|---|---|
| 1 Sammler | DB-Verbindung wird bei jedem Takt geprueft und neu aufgebaut | `collector/main.py` (`ping(reconnect=True)`) |
| 2 Sammler | Herzschlag nach jedem erfolgreichen DB-Schreiben; 5 min ohne Erfolg -> Prozess beendet sich, Docker startet neu | `collector/health.py` |
| 3 Docker | `restart: unless-stopped` + Healthcheck je Dienst, Start erst wenn MariaDB/VictoriaMetrics bereit | `docker-compose.yml` |
| 4 Host-Watchdog | jede Minute: unhealthy -> Neustart, fehlende Dienste anlegen, Deye-Daten in VictoriaMetrics aelter als 5 min -> Sammler neu, 30 min -> Push, 60 min + 3 Neustarts -> Pi-Neustart (max. alle 12 h), SSD > 85 % -> aufraeumen | `ops/keller-watchdog.py` + Timer |
| 5 Hardware | BCM-Watchdog: haengt das System, Neustart nach 1 min | `ops/systemd-watchdog.conf` |
| Platz | Docker-Logs 3 x 10 MB je Container, Journal max. 200 MB | `docker-compose.yml`, `ops/journald.conf` |

RS485-Adapter wird ueber `/dev/serial/by-id/...` eingebunden (bleibt nach USB-Reset und auf dem Pi 5 richtig).

## Bedienung

- Einrichten / nach Aenderungen in `ops/`: `sudo ~/keller-pi/ops/install.sh`
- Protokoll: `journalctl -u keller-watchdog -f`, Zustand: `/var/lib/keller-watchdog/state.json`
- Wartung (Watchdog greift nicht ein): `sudo touch /var/lib/keller-watchdog/pause`, danach `sudo rm ...`
- Sammler fuer direkten RS485-Test anhalten: `docker compose stop collector` wird respektiert,
  nach 30 min kommt eine Erinnerung, nach 2 h startet er automatisch wieder.
- Test ohne Eingriff: `sudo WATCHDOG_DRY=1 python3 ops/keller-watchdog.py`

## Umzug auf Pi 5

Alles liegt auf der SSD (Repo, systemd-Units unter /etc, Zustand unter /var/lib). Nach dem
Umstecken pruefen: `systemctl status keller-watchdog.timer`, `docker ps` (alle healthy).

## Reiter "Pi" im Dashboard

Der Watchdog schreibt jede Minute zusaetzlich den Zustand des Pi nach `/run/keller-pi/status.json`
(`ops/pi-status.py`, nur Arbeitsspeicher/tmpfs, keine SSD, keine Datenbank): Temperatur, CPU, RAM,
Platten, Drosselung/Unterspannung (`vcgencmd`), Netzteilspannung, Luefter; alle 5 min Container,
Fehler aus dem Journal (24 h) und Eingriffe des Watchdogs (7 Tage). Min/Max/Mittel fuer heute und
gestern sowie Stundenmittel 24 h entstehen aus den Minutenwerten und beginnen nach einem Neustart neu.
Das Dashboard liest die Datei ueber `/api/pi` (Mount `/run/keller-pi:/app/pistatus:ro`).

## Bericht für den gekapselten Zugang (22.12.2026)

Der Zugang `kellercode` sieht Dashboard, Docker und `/home/pi` absichtlich nicht. Damit er trotzdem prüfen kann, ob alles
läuft, schreibt der Watchdog jede Minute `/run/keller-bericht/bericht.json` (`ops/bericht.py`, nur Arbeitsspeicher,
root:kellercode, nur lesbar): Ergebnis des Datenchecks, Zustand des Pi und der Container, eingespielter Commit samt
fehlgeschlagener oder blockierter Einspielung. Es kommen nur einzeln aufgezählte Felder hinein, keine Protokolltexte
und keine Zugangsdaten. Fehlt ein Teil, steht dort `nicht_verfuegbar` (das heißt nicht „in Ordnung“). Alter prüfen: `erstellt` ist höchstens
wenige Minuten alt, sonst läuft der Watchdog nicht.

## Datencheck und Tests (21.12.2026)

Die Selbstheilung merkt, wenn Werte fehlen. Ob die gespeicherten Werte stimmen, prüft jeden Morgen ab 6 Uhr der
Datencheck (`web/datencheck.py`): Lücken, unmögliche Werte, Sprünge, hängende Messung, SMARD gegen Energy-Charts,
Zähler gegen aufsummierte Leistung. Ergebnis im Reiter „Pi“, Karte „Datencheck“. Der Watchdog pusht Unmögliches sofort,
Auffälliges erst am zweiten Tag in Folge, jeden Befund nur einmal, und auch, wenn der Check selbst ausfällt.

Jeder PR durchläuft automatische Tests (`tests/run.sh`) und eine Zweitprüfung, Ablauf in `CLAUDE.md`.
