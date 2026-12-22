# Arbeitsregeln für dieses Repo

`main` ist der Stand auf dem Pi: Der Pi holt neue Commits auf `main` jede Minute selbst und spielt sie ein.
Deshalb nie direkt auf `main` arbeiten, immer per Pull Request.

## Bevor der Nutzer nach einer Freigabe gefragt wird

1. **Tests:** Neues Verhalten und behobene Fehler bekommen einen Test in `tests/`. Lokal: `pip install -r tests/requirements.txt && tests/run.sh`.
   Der Check „Tests“ und „Container bauen“ im PR muss grün sein. Nie einen Test abschalten, um grün zu werden.
2. **Zweitprüfung:** Ein zweiter Agent, der den Code nicht geschrieben hat, prüft den Diff gegen `main`.
   - Er bekommt nur Auftrag und Diff, nicht die Einschätzung des Autors.
   - Er sucht: Rechen- und Einheitenfehler, falsche oder still fehlende Daten, Abstürze, Folgen für Akku/Wechselrichter
     und Selbstheilung, Zugangsdaten im Diff, fehlende Tests.
   - Befunde werden behoben oder in der PR-Beschreibung begründet. Danach prüft er die Änderungen nach.
   - Erst dann kommt in die PR-Beschreibung: `Zweitprüfung: bestanden @<Commit>`, das kurze Ergebnis in die Zeilen darunter.
     Bei Durchfallen: `Zweitprüfung: nicht bestanden @<Commit>`. Jeder weitere Commit macht den Vermerk ungültig.
     Nur diese eine Zeile „Zweitprüfung:“ verwenden und ersetzen, ohne Zusätze in der Zeile.
     Steht irgendwo sonst „nicht bestanden“, wird der Status nie grün.
   - Ergebnis: `gh api repos/{owner}/{repo}/commits/{sha}/status`, dort in `statuses` der Eintrag mit `context` „Zweitprüfung“
     (`pending` = ausstehend, `success` = bestanden, `failure` = durchgefallen). Er steht NICHT unter `check-runs`.
   - Bestanden gilt nur, wenn alles drei stimmt: Eintrag `success`, der letzte Lauf „Vermerk lesen“ war erfolgreich (sonst kann
     der Eintrag veraltet sein), und in der Beschreibung steht der Vermerk für den letzten Commit. Der Lauf allein sagt nichts.
3. „Tests“, „Container bauen“ und Status „Zweitprüfung“ am letzten Commit grün, fehlend zählt als nicht bestanden: Nutzer im Projekt-Chat fragen. **Merge nur nach seinem ausdrücklichen Ja.** Kein Auto-Merge.

## Daten

- Neue gespeicherte Messwerte in `web/datencheck.py` eintragen (Grenzen, Lücken, wenn möglich Zweitquelle).
- Einheiten im Speicher: Leistung Haus in W, Strommarkt in MW, Preise in ct/kWh, Zähler in kWh.
- Feste Annahmen (Quelle, Prüfdatum) gehören in `web/fakten.py`.
- Nur `collector/control.py` schreibt an den Wechselrichter, nur die freigegebenen Register.
