# Kassandra-Neubau: Grundsätze

Stand: 20.12.2026

Die Architektur der alten Kassandra bleibt fast vollständig erhalten: Schrittkette, „Python rechnet, das Modell formuliert“, Material und Regeln getrennt, Memory in Schichten, kein Fehler stoppt die ganze Antwort. Neu ist der Umgang mit Fehlern und die Größe der Bausteine. Diese acht Grundsätze gelten für jede Änderung am Neubau.

## Was bleibt

- **Eine Kassandra, eine Person.** Sie hat ein Gedächtnis und kennt einen Menschen. Wer sie auch nutzen will, betreibt seine eigene, unter seinem eigenen Benutzer. Teilen lassen sich die Modelldienste, deshalb spricht sie mit ihnen über Schnittstellen.
- **Python rechnet, das Modell formuliert.** Alles Berechenbare (Datum, Kalenderwochen, Rechnungen, Einheiten, Kalender- und ETF-Antworten) berechnet der Code.
- **Schrittkette mit sichtbarem Zwischenstand.** Das Modell löst nie alles auf einmal, und Code kann zwischen den Schritten eingreifen.
- **Material und Regeln getrennt.** Quellen haben eine Rangfolge (verbindlich, ergänzend, Hintergrund). Regeln kommen nur dazu, wenn ihr Block vorhanden ist.
- **Memory in Schichten.** Gesprächsstand, letzte Turns, Langzeitgedächtnis, Fakten, neu dazu eine laufende Kurzfassung.
- **Ein Fehler stoppt nie die ganze Antwort.** Fällt ein Teil aus, wird der Rest trotzdem ehrlich beantwortet.

## Die acht Grundsätze

1. **Klein anfangen, nur nach Messung reparieren.** Übernommen wird der Kern, nicht automatisch jede alte Reparatur. Eine Reparatur kommt nur zurück, wenn ein Testfall zeigt, dass das aktuelle Modell sie braucht.
2. **Der Zwischenstand ist ein festes Formular.** Jede Stufe ist beschrieben: was sie liest, was sie einträgt. Pro Mail wird der ganze Zwischenstand als eine Datei gespeichert.
3. **Jede Entscheidung fällt an genau einer Stelle.** Die Analyse wählt die Tools. Korrekturen gibt es nur in einer Liste benannter Regeln, jede mit einem Satz Beschreibung und einzeln abschaltbar. Die Liste ist `regeln.toml`, ein Test hält sie vollständig.
4. **Jede Reparatur zählt mit.** Korrekturen, Ersatzantworten und Grammatik-Eingriffe zählen, wie oft sie greifen. Was lange nicht greift, wird entfernt.
5. **Erst messen, dann ändern.** Git statt Patch-Werkzeug. Nach jeder Änderung läuft der Selbsttest mit einem Vergleich vorher/nachher.
6. **Das Modell steckt an einer Stelle.** Adresse, Backend, Denken und Eigenheiten des Modellservers liegen in einem einzigen Baustein. Die Pipeline weiß nicht, welches Modell dahintersteckt.
7. **Kleine Dateien mit einer klaren Aufgabe.** Jede Datei lässt sich einzeln verstehen und verbessern, auch von einer KI im Chat, ohne das ganze Projekt zu kennen. Richtwert: wenige hundert Zeilen. Geteilt wird nach dem, was sich zusammen ändert, nicht nach der Länge allein (siehe `projektstruktur.md`).
8. **Entscheidungen stehen in `docs/`, nicht in Kommentaren.** Kurze Notizen, warum etwas so gebaut ist. Kommentare im Code erklären, was er tut, nicht seine Geschichte. Notizen mit echten Terminen, Zeiten oder Antworten gehören nach `notizen/`, das nicht in Git liegt.

**Damit das so bleibt:** vor jeder Änderung [Etwas Neues einbauen](neuerung.md) durchgehen, nach jeder größeren Neuerung ein [Aufräumtag](aufraeumtag.md).

## Warum

Die alte Kassandra begann mit einem Kern von rund 1.000 Zeilen in einer Datei. Um ihn handhabbar zu halten, wurde er auf viele Dateien verteilt. Danach wuchs er über 72 Patches auf rund 21.000 Zeilen. Jede Reparatur war für sich sinnvoll, aber sie wurden dort eingebaut, wo der Fehler auftrat, ohne Messung und ohne dass sie je wieder entfernt wurden. Die Grundsätze 1, 3, 4 und 5 sollen genau diesen Kreislauf unterbrechen. Grundsatz 7 sorgt dafür, dass die Aufteilung nicht wieder zu einzelnen sehr großen Dateien führt.
