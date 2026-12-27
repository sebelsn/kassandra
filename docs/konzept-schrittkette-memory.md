# Das Konzept: Schrittkette und Gedächtnis

Stand 27.12.2026. Wie Kassandra arbeitet und warum. Genaue Werte stehen in `kassandra/config.py`, der Aufbau des Codes in `projektstruktur.md`.

## Die Schrittkette

Jede Mail bekommt eine Begleitkarte, ein Formular. An jeder Station erledigt das Modell oder ein Stück Code eine kleine Aufgabe und trägt das
Ergebnis ein: Analyse, Werkzeuge und Nachschlagen, Antwort, Prüfung. Die Reihenfolge legt der Code fest, nicht das Modell.

| Art | Wer legt die Schritte fest | Stärken | Schwächen |
| --- | --- | --- | --- |
| Fester Ablauf (Kassandra) | Der Code, das Modell füllt jeden Schritt aus | vorhersagbar, prüfbar, der Code kann eingreifen | weniger flexibel bei unerwarteten Wegen |
| Agent | Das Modell, in einer Schleife bis zum Ziel | flexibel | schwer vorherzusagen, teurer, schwer zu prüfen |

Für einen Mailassistenten mit festem Werkzeugkasten zählt Verlässlichkeit, deshalb der feste Ablauf. Große Modelle erledigen dieselbe Zerlegung unsichtbar
im Denkprozess. Dort kann kein Code eingreifen, und man sieht nicht, wo es schiefging.

**Grundregel:** Der Code rechnet, sucht und zitiert, das Modell formuliert.

- **Jeder Modellaufruf hat sein eigenes Fenster** von 8192 Tokens. Es bleibt absichtlich klein: schneller, weniger Speicher, und das Modell greift
  seltener zum Falschen. Echte Mails nutzen weniger als die Hälfte.
- **Werkzeuge:** höchstens zwei je Frage, in einer kurzen Schleife. So geht auch „Regnet es an meinem nächsten freien Tag?“ (Kalender, dann Wetter).
- **Denken** ist je Fragetyp einstellbar: Planung denkt mehr, Rechenergebnisse liefert das Werkzeug.
- **Felder der Analyse:** „absicht“, „gegeben“ und „unklar“ liest keine spätere Station. Sie bleiben, weil das Aufschreiben dem Modell messbar hilft.
- **Fester Teil zuerst:** Anweisungen stehen am Anfang jedes Prompts, Veränderliches am Ende. So kann llama.cpp den Anfang wiederverwenden.

## Das Gedächtnis

| Schicht | Inhalt |
| --- | --- |
| Gesprächsstand | Thema, Begriffe, letzte Werkzeuge, letztes Ergebnis |
| Letzte Turns | die letzten drei Fragen und Antworten des Gesprächs |
| Kurzfassung | was aus diesem Fenster gefallen ist, eine Zeile je Turn, ohne Modell gebaut |
| Langzeit | Erinnerungen aus anderen Gesprächen, dazu Themen mit einer Zusammenfassung vom Modell |
| Fakten | was der Nutzer mit `/merke!` hinterlegt; von allein erkannte werden vorerst nur protokolliert |

- **Suche im Langzeitgedächtnis:** Embedding und Stichworte finden Kandidaten, der Reranker entscheidet. Die Ähnlichkeit allein entscheidet nie, denn
  Vektoren erkennen auch die Satzform wieder.
- **Vergessen:** Was abgerufen wird, bleibt. Was nie wieder gebraucht wird, verblasst nach Monaten.
- **Erinnerungen sind keine Quelle.** Sie enthalten Kassandras eigene Antworten, auch falsche. Im Prompt heißen sie deshalb „keine geprüfte
  Quelle“, und aktuelle Ergebnisse gehen immer vor.
- **Offen:** In langen Gesprächen fehlt die Mitte, siehe `offene-punkte.md`.

## Nachschlagen

Wikipedia und Wiktionary liegen als ZIM-Dateien auf dem Server, ohne Internet und ohne Sprachmodell durchsucht.

| Art | Wann | Gewicht |
| --- | --- | --- |
| `/kiwix!`, `/dict!` | auf Befehl | Hauptquelle; ohne Treffer sagt sie das |
| Hintergrund | von allein bei Wissensfragen, wenn kein Werkzeug gebraucht wird | ergänzend, mit strengerer Schwelle: Ein falscher Artikel schadet mehr als ein fehlender |

1. Die Analyse nennt die **Gegenstände** als Lexikon-Stichwort, bei mehrdeutigen mit Zusatz („Merkur (Planet)“). Bei Vergleichen bekommt jeder
   seinen eigenen Artikel, höchstens drei.
2. Titel und Volltextsuche liefern Kandidaten, Begriffsklärungen werden aufgelöst. Eine erste Bewertung der Einleitungen wählt die besten aus.
3. **Der Reranker liest diese Artikel ganz.** Es gewinnt der mit dem besten Abschnitt, denn die Einleitung verrät oft nicht, was weiter hinten steht.
4. Die besten Abschnitte kommen mit der Einleitung in den Kontext, zusammen rund 1250 Tokens. Das Ganze dauert etwa eine Sekunde.

Grenze: Was nicht im Auszug steht, ergänzt das Modell manchmal aus dem Kopf, und dann auch falsch.

## Was als Quelle taugt

Bleibendes, gegliedertes, erklärendes Wissen ohne Mission. Keine Tabellenwerke (beim Zerlegen verrutschen die Spalten), nichts schnell Veraltendes, nichts, das
überzeugen will. Websuche bewusst nicht: zu brüchig, nicht privat, und fremder Text käme ungeprüft ins Modell.
