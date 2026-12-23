# Prüfstand: Testfälle

Die Rohdaten stammen aus den Experimenten der alten Kassandra (Ordner `kassandra_fragen_stichproben`, Dezember 2026, Modell Granite 4.1 3B mit LoRAs bzw. 30B als Teacher). Sie werden zu Testfällen, sobald der zugehörige Baustein im Neubau entsteht. Erst dann steht fest, in welchem Format ein Testfall gebraucht wird.

| Rohdatei | Inhalt | Wird zu Testfällen für |
| --- | --- | --- |
| `uebernommen.txt` | Grammatik-Korrekturen, die übernommen wurden (Regel, Stelle, vorher → nachher) | `pipeline/grammatik.py`: muss korrigieren |
| `abgelehnt.txt` | Korrekturen, die abgelehnt wurden, mit Grund | `pipeline/grammatik.py`: darf nicht verschlimmern |
| `grammatik_llm_test.txt` | Satz-Neuschreiben durch das Modell, vorher/nachher, übernommen oder nicht | `pipeline/grammatik.py` mit `prompts/grammatik_satz.md` |
| `gramm_treffer.txt`, `gramm_stichprobe.txt` | LanguageTool-Treffer in echten Antworten, darunter Fehlalarme (z. B. Großschreibung bei „Karibischen Gewässern“) | Regelauswahl und Fehlalarme der Grammatik |
| `stil3_grammatik.txt` | Protokoll eines Laufs mit Grammatik im Modus „fix“ | Ablauf und Zeitbedarf der Grammatik |
| `sie52.txt` | 52 Antworten, in denen Kassandra gesiezt hat | `pruefstand/bewertung.py`: Prüfung der Anrede muss anschlagen |
| `aufz_zeilen.txt` | Antworten mit Aufzählungen und Zeilenumbrüchen trotz Fließtext-Vorgabe | `pruefstand/bewertung.py`: Form und Länge der Antwort |
| `tools_ohne_call.txt` | Fälle, in denen ein Tool verlangt war, das Modell aber keinen Aufruf erzeugt hat | `pipeline/werkzeugstufe.py`, Router-Regel „Tool erzwingen“ |
| `check_tools_lauf.txt` | Rohe Tool-Aufrufe aus einem Lauf, u. a. fehlerhafter Python-Code | `pipeline/werkzeugstufe.py`, Korrekturrunde bei Rechenfehlern |
| `thread.txt` | Ausführliche Darstellung einer Kette mit Analyse, Tools und Antwort pro Frage | Vorbild für das Format von `protokoll/mitschnitt.py` |
| `vergleich.txt`, `kombi.txt` | Vergleichsberichte zweier Läufe (Basis gegen LoRA bzw. Kombination) | Vorbild für das Format von `pruefstand/vergleich.py` |

Nicht übernommen (nur für das Training relevant): `export_*.txt`, `stichprobe_*.txt`, `token_laengen.txt`, `beispiel.txt`, `ids_sie.txt`, `analyse.txt`, die leeren Dateien und `fragen_entwurf.md` (vollständig in `fragen/pool.md` enthalten).
