# Kassandra: Schrittkette und Memory – Einordnung

Stand: 20.12.2026

Die Schrittkette der Kassandra-Pipeline bleibt im Neubau erhalten. Für einen Mailbot mit festem Werkzeugkasten, verbindlichen Ergebnissen und einem Modell mit 3,4B aktiven Parametern ist sie das passende Muster. Ein klar besseres, moderneres Vorgehen gibt es für diesen Fall nicht. Das vierschichtige Memory bleibt ebenfalls, mit zwei Ergänzungen.

## Einordnung: Workflows und Agenten

| Art | Wer legt die Schritte fest | Stärken | Schwächen |
| --- | --- | --- | --- |
| Workflow (Prompt Chaining, Routing, Prüfschritt) | Der Code; das Modell füllt jeden Schritt aus | Vorhersagbar, prüfbar, Code kann eingreifen | Weniger flexibel bei unvorhergesehenen Wegen |
| Agent (Werkzeugschleife) | Das Modell, in einer Schleife bis zum Ziel | Flexibel | Schwerer vorherzusagen, teurer, schwer zu prüfen |

Faustregel: Workflows nehmen, wenn die Aufgabe gut beschreibbar ist und Verlässlichkeit zählt, Agenten erst, wenn die Wege nicht vorhersehbar sind. Kassandra ist ein Workflow und fällt klar in die erste Gruppe.

Der entscheidende Vorteil: Zwischen den Schritten kann Code eingreifen, und jeder Zwischenstand lässt sich loggen. Große Modelle mit Reasoning schaffen die Aufgabe oft in einem Schritt. Dann passiert die Zerlegung aber unsichtbar im Denkprozess des Modells, wo kein Code eingreifen kann.

## Modernisierung innerhalb der Kette

Die Kette bleibt fest. Drei Stellen lassen sich verbessern, ohne das Prinzip aufzugeben.

1. **Mehrere Tools in einem Schritt erlauben.** Die Analyse ist fest auf „nur EINEN Tool-Namen“ eingestellt. „Regnet es an meinem nächsten freien Tag?“ braucht aber Kalender und Wetter. Vorschlag: eine begrenzte Schleife nur in der Tool-Stufe, höchstens zwei oder drei Runden.
2. **Das Denken in der Antwortstufe prüfen.** Die Kette hat das Denken schon erledigt, und die Regel „numeric“ verbietet das Nachrechnen. Denkt Bienenelfe in der letzten Stufe trotzdem, kann es Tool-Werte neu herleiten und ihnen widersprechen. Mit dem Selbsttest vergleichen: Denken in der Analyse statt in der Antwortstufe.
3. **Kosten über den Prompt-Cache senken.** Der feste Teil jedes Prompts (Systemprompt, Beispiele, Regeln) steht immer gleich am Anfang, veränderliche Teile wie Zeitstempel und Gesprächsstand kommen ans Ende. Dann kann llama.cpp den Cache wiederverwenden. Wird bei den Runtimes vertieft.

## Memory

Das threadübergreifende Gedächtnis ermöglicht ein praktisch nie endendes Gespräch und hält den Kontext bei 8K.

| Schicht | Rolle | Inhalt |
| --- | --- | --- |
| Gesprächsstand | Arbeitsgedächtnis | Thema, Begriffe, letzte Tools, letzter Wert |
| Letzte Turns | Arbeitsgedächtnis | Jüngste Turns des eigenen Threads, vorherige Fragen |
| Graph-RAG | Langzeitgedächtnis | Zusammenfassungen mit Embeddings, Clustern, Reranker, Verfall |
| Fakten | Festes Profil | /merke!, /vergiss!, automatisch erkannte Fakten |

Die Begrenzung auf 8K bleibt, obwohl Bienenelfe viel mehr Kontext könnte: weniger KV-Cache, schnellere Antworten, kein überladenes Modell.

Zwei Punkte für den Neubau:

- **Falsche Antworten landen dauerhaft im Gedächtnis.** Die Zusammenfassungen entstehen aus Kassandras eigener Antwort. Tool-Tags und die Regel „aktuelles Tool-Ergebnis vor Erinnerung“ fangen einen Teil ab. Besser: nur gesicherte Teile speichern oder Erinnerungen als „hat Kassandra gesagt“ kennzeichnen statt als Tatsache.
- **Eine laufende Kurzfassung fehlt.** Zwischen den letzten Turns und dem Langzeit-RAG fehlt ein Rollup des aktuellen Gesprächs in ein bis zwei Absätzen, nach jedem Turn fortgeschrieben. So bleibt der rote Faden über viele Mails erhalten.

Offene Frage: Gehen in längeren Gesprächen in der Praxis Bezüge verloren? Davon hängt ab, ob das Rollup nötig ist.

## Nachschlagen und Wörterbuch (Stand 21.12.2026)

Die externe Stufe der alten Pipeline ist zurück: `/kiwix!`, `/dict!` und beide als Hintergrund ohne Befehl. Jeder
Schritt ist auf dem Prüfstand gemessen (Kataloge W, H, D in `pruefstand/fragen/`, Folgerungen in
`docs/bienenelfe.md`).

| Modus | Wann | Was in den Kontext kommt | Gewichtung |
| --- | --- | --- | --- |
| `/kiwix!` | Befehl irgendwo in der Mail | Einleitung und die drei besten Abschnitte, bei zwei Gegenständen je Artikel Einleitung und zwei | Hauptquelle; ohne Treffer ehrlich „nichts gefunden“ |
| Wiki-Hintergrund | faktenfrage, beschreibung, bewertung ohne Werkzeug | Einleitung, bei beschreibung zwei Abschnitte | ergänzend, Modell verlässt sich auf sein Wissen |
| `/dict!` | Befehl | deutscher Teil des Wiktionary-Eintrags (bis 3500 Zeichen) | Hauptquelle; ohne Eintrag ehrlich |
| Wörterbuch-Hintergrund | Analyse nennt ein Wort (Feld `wort`) | wie `/dict!` | ergänzend |

Gegenüber der alten Pipeline neu:

- **Gegenstände:** Die Analyse nennt die Dinge, um die es geht, als Lexikon-Stichwort, bei Vergleichen zwei,
  mehrdeutige mit Wikipedia-Zusatz („Thomaskirche (Leipzig)“). Jeder Gegenstand bekommt seinen eigenen Artikel.
- **Artikelwahl:** Begriffsklärungen werden aufgelöst, entschieden wird nach dem Mittel beider Reranker-Runden,
  Anschlussfragen werden mit dem Thema davor bewertet.
- **Abschnitte:** Der Reranker liest die besten Artikel ganz und wählt die passenden Abschnitte (seit 24.12.2026, vorher Embedding und ColBERT).
  Die Einleitung steht immer vorn. Nachschlagen im Schnitt 5 s statt 8,5 s.
- **Dienste:** Embedding und Reranker als zwei getrennte Dienste (Projekt `vektorsuche`: `ov-embedding` auf der NPU,
  `ov-reranker` auf der iGPU) mit Wächter; ein hängendes Gerät beendet seinen Dienst selbst, systemd startet ihn neu.
- **Wörterbuch:** ganzer deutscher Teil statt 900 Zeichen, Flexionsformen bringen die Grundform mit.

Ergebnis: Bienenelfe baut den Hintergrund wie eigenes Wissen ein, ohne Sätze zu übernehmen, und sagt ehrlich, wenn
etwas fehlt. Grenze: Was nicht im Auszug steht, kann das Modell trotzdem erfinden. Kosten: faktenfrage +1–3 s,
beschreibung +6–10 s.
