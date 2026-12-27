# Etwas Neues einbauen

Vor jeder neuen Funktion, Regel oder Quelle durchgehen. Bei Kleinigkeiten geht das im Kopf, aber keine Frage wird übersprungen.

## Vorher

| | Frage | |
| --- | --- | --- |
| 1 | Wird es gebraucht? | In einem Satz sagen, was im Alltag fehlt. Fehler erst beheben, wenn sie zweimal auftreten. |
| 2 | Gibt es das schon? | Code, `regeln.toml` und Prompts durchsuchen. Die kleinste Lösung zuerst: Einstellung, Satz im Prompt, Textdatei, erst dann Code. |
| 3 | Ist der Stand sauber? | Nichts Offenes in Git, Tests laufen, nichts Dringendes in `offene-punkte.md`. |
| 4 | Woran erkenne ich, dass es hilft? | Fünf bis zehn Fragen aufschreiben, auch solche, bei denen es **nicht** greifen darf. Den heutigen Stand messen, zweimal. |

## Dabei

- **Eins nach dem anderen.** Eine Änderung, dann messen. Zwei auf einmal sagen nicht, welche geholfen hat.
- **Der Code rechnet, sucht und zitiert, das Modell formuliert.**
- **Ursache statt Symptom.** Eine Sonderregel kommt mit Grund und Schalter in `regeln.toml`.
- **Prompts wachsen nicht.** Kommt ein Satz dazu, fliegt möglichst einer raus. Beispiele nie aus den Fragenkatalogen.
- **Ein Test** für genau den Fall, um den es geht.

## Danach

| | Frage | |
| --- | --- | --- |
| 5 | Ist es besser geworden? | Dieselben Fragen wie vorher. Nur was über das Rauschen hinausgeht, zählt. **Wenn nicht: wieder raus.** |
| 6 | Passt es noch in den Kontext? | Bei neuem Material `python3 pruefstand/kontext_messen.py` |
| 7 | Ist es notiert? | README, Baum in `projektstruktur.md`, `kassandra.beispiel.toml`. Aus `ideen.md` und `offene-punkte.md` streichen, Messwerte nach `notizen/`. |
| 8 | Ist aufgeräumt? | Alter Weg entfernt, Versuchsdateien und Zweige gelöscht, eingecheckt. |
| 9 | Läuft es im Alltag? | Dienst neu starten, eine echte Mail schicken, ein paar Tage benutzen. |

Danach kommt der [Aufräumtag](aufraeumtag.md), dann erst die nächste Neuerung.
