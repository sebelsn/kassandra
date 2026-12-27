# Projektstruktur

An den Ordnern lässt sich die Schrittkette ablesen, und jede Datei hat eine Aufgabe. Ausführlicher steht sie in ihrer ersten Zeile. Ein Test
(`tests/test_projektstruktur.py`) meldet, wenn der Baum nicht mehr zum Code passt.

```
├── kassandra/                  Der Code
│   ├── start.py                Alle Befehle: kassandra dienst, pruefen, frage, …
│   ├── dienst.py               Der Mail-Dienst: wartet auf Mails und beantwortet sie
│   ├── ablauf.py               Die Schrittkette, nur die Reihenfolge
│   ├── zustand.py              Die Begleitkarte: das Formular, das durch die Kette wandert
│   ├── config.py               Liest und prüft kassandra.toml, setzt Standards
│   ├── befehle.py              Befehle in Mails: /merke!, /fakten!, /hilfe! …
│   ├── regeln.py               Verzeichnis der Sonderregeln (regeln.toml)
│   ├── prompts.py              Lädt die Texte aus prompts/
│   ├── zeit.py                 Datum und Uhrzeit für das Modell
│   ├── zitate.py               Zitate aus der Wikiquote für die Wochenmail
│   ├── pruefen.py              kassandra pruefen
│   ├── lauf_befehl.py          kassandra frage und analyse
│   ├── grammatik_befehl.py     kassandra grammatik
│   ├── wochenmail_befehl.py    kassandra wochenmail
│   │
│   ├── mail/
│   │   ├── postfach.py         Mails holen, auf neue warten (IMAP)
│   │   ├── lesen.py            Zerlegen: Absender, Text ohne Zitate, Gesprächskennung
│   │   ├── htmltext.py         HTML-Mails zu lesbarem Text
│   │   └── senden.py           Antwort bauen und verschicken (SMTP)
│   │
│   ├── pipeline/               Die Stationen der Kette
│   │   ├── analyse.py          Worum geht es, welche Werkzeuge braucht es?
│   │   ├── werkzeugstufe.py    Werkzeuge aufrufen
│   │   ├── nachschlagen.py     Wikipedia
│   │   ├── woerterbuch.py      Wiktionary
│   │   ├── lage.py             Schichten, Termine und auffälliges Wetter
│   │   ├── kontext.py          Material und passende Regeln zusammenstellen
│   │   ├── antwort.py          Die Antwort schreiben
│   │   ├── grammatik.py        Grammatik prüfen
│   │   └── wochenmail.py       Was nächste Woche ansteht
│   │
│   ├── werkzeuge/              Eine Datei je Werkzeug, neue werden von allein gefunden
│   │   ├── datum.py            Abstände, Wochentage, Kalenderwochen
│   │   ├── kalender.py         Termine und Schichten
│   │   ├── zeitkonto.py        Überstunden
│   │   ├── wetter.py
│   │   ├── astro.py            Sonne, Mond, Planeten
│   │   ├── entfernung.py       Luftlinie zwischen zwei Orten
│   │   ├── vektor.py           Strecke und Richtung
│   │   ├── einheiten.py        Umrechnen
│   │   ├── rechnen.py          Rechnungen in abgesichertem Python
│   │   ├── etf.py              Kurse
│   │   ├── _zeitbezug.py       „übermorgen“, „nächste Woche“ → Datum
│   │   ├── _feiertage.py
│   │   ├── _stichworte.py      Woran der Kalender freie Tage und Dienst erkennt
│   │   ├── _bahnen.py          Entfernungen im Sonnensystem
│   │   └── _netz.py            Abruf aus dem Internet
│   │
│   ├── wiki/
│   │   ├── zim.py              Die Wikipedia-Datei lesen und durchsuchen
│   │   ├── abschnitte.py       Artikel in Abschnitte zerlegen
│   │   ├── rangfolge.py        Die besten Artikel und Abschnitte auswählen
│   │   └── woerterbuch.py      Wiktionary-Einträge
│   │
│   ├── memory/
│   │   ├── datenbank.py
│   │   ├── gespraechsstand.py  Die letzten Turns des Gesprächs
│   │   ├── kurzfassung.py      Laufende Kurzfassung langer Gespräche
│   │   ├── anrede.py           Nimmt die Anrede mit Namen aus früheren Antworten
│   │   ├── fakten.py           Was Kassandra sich merken soll
│   │   ├── fakten_auto.py      Fakten von allein erkennen
│   │   ├── langzeit.py         Erinnerungen aus anderen Gesprächen
│   │   ├── stichworte.py       Stichwortsuche dafür
│   │   ├── graph.py            Verbindungen zwischen Erinnerungen
│   │   ├── themen.py           Zusammenfassungen verbundener Erinnerungen
│   │   └── staerke.py          Vergessenskurve
│   │
│   ├── modell/                 Der einzige Ort, der mit den Diensten spricht
│   │   ├── verbindung.py       Gemeinsame Verbindung, Socket oder Netzwerk
│   │   ├── sprachmodell.py
│   │   ├── embedding.py
│   │   ├── reranker.py
│   │   └── languagetool.py
│   │
│   ├── protokoll/
│   │   └── mitschnitt.py       Die Begleitkarte jeder Mail als Datei
│   │
│   └── pruefstand/
│       └── fragen.py           Liest Fragenkataloge
│
├── prompts/                    Alles, was das Modell zu lesen bekommt; regeln/: eine Datei je Regel
├── pruefstand/                 Fragenkataloge und Messungen
├── tests/                      Automatische Tests, laufen ohne Server
├── deploy/                     Dienste für systemd, Türsteher für git push
└── docs/                       Grundsätze, Ideen, offene Punkte
```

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
