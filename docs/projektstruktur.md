# Projektstruktur

An den Ordnern lässt sich die Schrittkette ablesen, und jede Datei hat eine Aufgabe. Welche, steht in ihrer ersten Zeile. Diese Übersicht nennt
deshalb nur Ordner und Einstiege. Die Liste aller Dateien erzeugt der Code selbst:

```bash
for f in $(git ls-files 'kassandra/*.py'); do echo "$f: $(head -1 $f)"; done
```

## Ordner

| Ordner | Inhalt |
| --- | --- |
| `kassandra/` | Der Code. Direkt darin: Befehle, Dienst, Config und das Formular `zustand.py` |
| `kassandra/mail/` | Mails holen, zerlegen, verschicken |
| `kassandra/pipeline/` | Die Stationen der Schrittkette, eine Datei je Station |
| `kassandra/werkzeuge/` | Eine Datei je Werkzeug. Mit `_` am Anfang: Hilfen, die mehrere Werkzeuge teilen |
| `kassandra/wiki/` | Wikipedia und Wiktionary lesen, Artikel und Abschnitte auswählen |
| `kassandra/memory/` | Gesprächsstand, Fakten, Langzeitsuche, Themen |
| `kassandra/modell/` | Der einzige Ort, der mit den Modelldiensten spricht |
| `kassandra/protokoll/` | Mitschnitt jeder Mail |
| `prompts/` | Alles, was das Modell zu lesen bekommt. `regeln/`: eine Datei je Regel |
| `pruefstand/` | Fragenkataloge und Messungen |
| `tests/` | Automatische Tests, laufen ohne Server |
| `deploy/` | Dienste für systemd, Türsteher für `git push` |
| `docs/` | Grundsätze, Ideen, offene Punkte |

Außerhalb des Projekts: `~/.config/kassandra/` (Einstellungen, Passwörter, eigene Listen) und `~/.local/share/kassandra/` (Datenbank, Mitschnitte,
Läufe).

## Der Weg einer Mail

`dienst.py` holt die Mail und füllt das Formular (`zustand.py`). `ablauf.py` schickt es durch die Stationen und enthält nur deren Reihenfolge.
Jede Station liest, was schon darauf steht, und trägt ihr Ergebnis ein. Am Ende baut `mail/senden.py` daraus die Antwort.

## Wo ändere ich was?

| Ich will … | Dann hier |
| --- | --- |
| Ton und Charakter ändern | `prompts/persona.md` |
| eine Regel ändern | `prompts/regeln/`, Übersicht mit `kassandra regeln` |
| ein Werkzeug hinzufügen | neue Datei in `kassandra/werkzeuge/`, sie wird von allein gefunden |
| eine Einstellung hinzufügen | `kassandra/config.py` und `kassandra.beispiel.toml` |
| eine Station hinzufügen | neue Datei in `kassandra/pipeline/`, dann in `ablauf.py` einreihen |

## Wann eine Datei teilen oder zusammenlegen?

Nicht nach der Länge, sondern danach, was sich zusammen ändert. Muss für eine kleine Änderung immer dieselbe zweite Datei mit, gehören beide
vermutlich zusammen. Git zeigt es: Stand 27.12.2026 kamen 60 % der Änderungen am Code mit höchstens drei Dateien aus.
