# Ideen für später

Sammlung von Ideen, die beim Neubau noch nicht umgesetzt werden. Jede Idee mit Herkunft und dem Baustein, zu dem sie gehört.

## Reihenfolge (24.12.2026)

1. Veröffentlichung, 2. Vektorsuche beschleunigen, 3. Vision. Nacheinander, nicht nebeneinander.

## Vektorsuche beschleunigen (24.12.2026)

**Reranker auf der Grafikkarte (gebaut 24.12.2026):** bge-reranker-v2-m3 in vLLM, rund 1 GB, 10- bis 20-mal so schnell wie auf der iGPU
bei gleicher Reihenfolge. Damit sind drei Artikel als Hintergrund bezahlbar, sobald die Auswahl stimmt („Data“ führte zu „Data (Berg)“).

Offen:

- **ColBERT ist entfernt (26.12.2026).** Der Reranker auf der Grafikkarte liest die Artikel selbst. Für einen Index wäre ColBERT zu groß: ein
  Vektor je Token statt je Abschnitt, bei drei Büchern rund 2,5 GB statt 20 MB. Der Dienst dafür steckt weiter in `vektorsuche`.
- **Embedding als zweite Meinung beim Hineinlesen: gemessen, verworfen.** Bei bis zu 379 Abschnitten je Frage änderten Vorauswahl und
  Veto durch das Embedding nichts, eine Mischung war nicht besser, und es kostet noch einmal so viel Zeit wie der Reranker
  (`pruefstand/embedding_messen.py`). Der Einbruch aus arXiv 2411.11767 zeigt sich bei dieser Menge nicht.
- **Reranker auf der NPU:** als Anleitung in `vektorsuche`, mit Datum und Versionen, ohne Versprechen auf Pflege.

## Veröffentlichung

- README nennt, was zugeschnitten ist: Feiertage nur für Brandenburg (`_feiertage.py`, später Bundesland in die Config), Schichtmodell, Hardware.
- Übersicht der Stationen als Grafik für die README.
- Anleitungen einzeln in `docs/einrichten/`, weil jeder Dienst durch eine beliebige passende Schnittstelle ersetzbar ist:
  Sprachmodell (llama.cpp bauen, Bienenelfe laden), Kalender (Radicale als CalDAV-Server; Kassandra liest dessen .ics-Dateien).
- `vektorsuche` bekommt ein eigenes Repository, samt Anleitung, BGE-M3 und Reranker für OpenVINO vorzubereiten.
- Technisches Grundverständnis wird vorausgesetzt. Installer nur, wenn sich dafür ein Bedarf zeigt.

## Mails an Kontakte

Kassandra liest die Kontakte aus Radicale (CardDAV) und schreibt im Auftrag an diese Personen. Bedingungen: Auftrag nur vom
erlaubten Absender, Empfänger nur aus einer eigenen Freigabeliste, und der Entwurf geht zuerst an den Nutzer; verschickt wird
erst nach seinem „Ja“. Aufträge aus weitergeleitetem oder zitiertem Text zählen nicht.

## Rechenschritte als Kommentare im Python-Code

Herkunft: `kassandra_fragen_stichproben/prompt_zwischenwerte.txt`. Baustein: `prompts/werkzeuge.md` (execute_python).

Das Modell schreibt bei jedem Rechenschritt zuerst einen Kommentar mit dem Schritt und den konkreten Zahlen samt Ergebnis, danach die Zuweisung. Beispiel:

```python
# 3 Kisten mit je 12 Flaschen = 36 Flaschen
bottles = 3 * 12
```

Nutzen: Der Rechenweg wird nachvollziehbar und kann in der Antwort erklärt werden. Mit dem Prüfstand testen, ob es die Fehlerquote bei Textaufgaben senkt oder nur die Antwort verlängert.

## Hybride Suche mit spärlichen BGE-M3-Vektoren

Baustein: `modell/embedding.py`, `werkzeuge/wiki/`, `memory/abruf.py`. Der NPU-Server liefert bisher dichte und ColBERT-Vektoren. Spärliche Vektoren (Stichwortgewichte) würden bei Eigennamen, Zahlen und seltenen Begriffen helfen. Voraussetzung: ein zusätzlicher Endpunkt im NPU-Server.

## Zitate aus Wikiquote (26.12.2026)

Die deutsche Wikiquote gibt es bei Kiwix als ZIM-Datei, ohne Bilder 16 MB. Bleibendes Wissen, und eine Schwäche von Sprachmodellen: Sie
erfinden Zitate oder ordnen sie falsch zu. **Empfehlung: ja, vor den Büchern,** als Probe für eine zweite Quelle.

- **Wochenmail:** ein Zitat als Abschluss, wie „Quote of the Day“, passend zur Woche, ohne Wiederholung.
- **Auf Nachfrage:** „Hast du ein Zitat über Geduld?“, „Von wem ist der Spruch …?“. Nie ungefragt in gewöhnlichen Antworten.
- **Der Wortlaut kommt aus dem Code,** samt Autor und Quelle. Das Modell wählt höchstens aus und schreibt den Satz davor.
- Nur belegte Zitate, keine „zugeschriebenen“, außer die Frage gilt genau der Herkunft.

**Aufbau geprüft (Ausgabe Oktober 2026):** Auf den 4864 Themenseiten ist jedes Zitat ein Listenpunkt „Zitat“ – Autor, Werk. Ohne Rubriken
wie Werbesprüche und Bibel passen zwei Drittel sauber in dieses Muster, das sind 12.551 verschiedene Zitate. Der Rest fällt weg.

- Das Sterbejahr steht auf der Seite des Autors. Nur Autoren, die bis 1955 gestorben sind, halten Tagespolitik fern.
- Kurz (bis 160 Zeichen), mit Werk und aus dieser Zeit: **6244 Zitate** zu 1785 Themen von 960 Autoren.
- Die ganze Datei zu lesen dauert 15 s. Einmal lesen und speichern genügt.
- Offen: Wie passt ein Zitat zur Woche, und wie bleiben düstere (Tod, Krieg, Verzweiflung) draußen?

## Eigene Bücher (25.12.2026)

Bücher aus dem eigenen Regal durchsuchbar machen, nur auf dem eigenen Rechner. **Empfehlung: ja, als Befehl `/buch!`, frühestens Mitte Januar
2027**, wenn der alte Nachschlageweg entfernt ist. Dann gibt es eine Suche für Wikipedia und Bücher statt zwei.

**Erprobt mit `pruefstand/buch_fragen.py`:**

| Versuch | Ergebnis |
| --- | --- |
| Englisches Buch, Markdown | richtiges Kapitel dreimal auf Platz 1, deutsche Antworten klangen übersetzt |
| Deutsches Buch, EPUB, 651 Abschnitte | in 2,9 s eingebettet, Suche 0,5 s, richtige Kapitel, natürliches Deutsch |
| Frage, die nicht ins Buch gehört | alle Bewertungen 0,000, die Antwort sagte es ehrlich |

**So bauen:**
- EPUB lesen, an den Überschriften zerlegen (250 Tokens, ohne Überlappung), Vektoren einmal berechnen und speichern. Eine ZIM-Datei ist unnötig.
- Embedding wählt vor, Reranker entscheidet, die fünf besten Stellen gehen in Buchreihenfolge an das Modell.
- Die Quelle nennt der Code, nicht das Modell: Es gab auch dann einen Abschnitt an, wenn nichts gefunden war.
- Alle Bücher im Ordner gelten auf Befehl. Im Unterordner `implizit/` liegen Symlinks auf die Bücher, die von allein mitlesen dürfen: nur
  Nachschlagewerke (Linux, Shell), keine Bücher mit einer Meinung oder schnell veraltendem Stand. Die Antwort sagt, aus welchem Buch sie stammt.
- Von allein nur unter denselben Bedingungen wie die Wikipedia (Wissensfrage, kein Werkzeug) und ab etwa 0,3. Von 1569 gewöhnlichen Fragen
  blieben damit drei Fehlalarme. Buch und Wikipedia treten in derselben Bewertung an, sonst gewinnt eine Randbemerkung im Buch.
- Zusätzlich BM25: Befehlsnamen wie `chmod` findet das Embedding schlecht. Über Dreiergruppen von Buchstaben (SQLite FTS5 `trigram`) fände es auch
  Beugungen und Tippfehler wie „ExMachina“. Eine fertige Fassung in Python lag bis zum 26.12.2026 in `wiki/vorfilter.py` (Git).
- Keine festen Schwellen zwischen zwei Sprachen, dort vergibt der Reranker niedrige Werte.

**Grenzen:** Bücher und Index liegen außerhalb des Projekts und kommen nie ins Repo. Mitschnitte enthalten Auszüge. Antworten gehen per Mail
hinaus: nur für den Besitzer freischalten, in eigenen Worten antworten.

## Vision

Siehe `vision-alt.md`. Erste Ausbaustufe: OCR.

**Granite als Bildstation (24.12.2026):** Das alte, selbst trainierte Granite 4.1 3B (SigLIP2, Projektor, LoRA) muss nicht auf Bienenelfe
umziehen. Es beschreibt das Bild, Bienenelfe bekommt den Text als Material. Kein neues Training nötig.
- Projektor und LoRA passen nur zu ihrem eigenen Modell (innere Breite: Granite 3B 2560, 8B 4096, Bienenelfe-Mini 1024). vLLM lädt einen
  schmaleren Adapter ohne Fehlermeldung auch in ein breiteres Modell; das heißt nicht, dass er dort wirkt.
- Danach: Granite 4.0 1B mit demselben Verfahren trainieren (volles Fine-Tuning statt LoRA) und gegen das 3B messen. Vorher einen Teil der
  Beispiele als Prüfung zurücklegen. Lohnt sich, wenn der Grafikspeicher für das 3B neben Bienenelfe fehlt.

**Ganz ohne Bild-Sprachmodell (24.12.2026):** SigLIP2 vergleicht das Bild mit einer festen Liste von Begriffen, nicht nur Dinge, auch
„Gegenlicht“, „Froschperspektive“ oder „unscharfer Hintergrund“. YOLOE liefert Objekte mit Ort und Größe, daraus berechnet Python den
Bildaufbau. Farben und Helligkeit aus `vision_shared.py`, Text per OCR. Bienenelfe macht daraus Sätze.
- Für Licht, Perspektive und Tiefenschärfe reicht vielleicht ein kleiner Klassifikator auf den SigLIP2-Vektoren, trainiert mit den alten
  Beispielen: Minuten statt Tage.
- Grenze: Handlungen und Beziehungen („Hund klaut Wurst“) und alles, was nicht auf der Liste steht. Dafür bleibt Granite.
- Vor einer Veröffentlichung die Lizenz von YOLOE prüfen.
- **Messen, korrigieren, lesen:** SigLIP2 erkennt „Dokument“. Dann sucht Python die vier Ecken des Blatts (Kontur, notfalls die Maske von
  YOLOE), entzerrt es, gleicht das Licht aus und gibt es der OCR. Schärfe wird gemessen: zu unscharf → Kassandra bittet um ein neues Foto,
  statt zu raten. Die alten Trainingsbilder (TAD66K) sind Alltagsfotos, für Dokumente braucht es eigene Testbilder.

Weg aus der Zeit mit Mistral 7B: Ein kleines Vision-Modell als eigene Station bekommt das Bild UND eine Kopie der Frage. So
notiert es, wonach gefragt ist, statt alles gleichmäßig zu beschreiben. Das Hauptmodell sieht nur diese Notiz.

Platz dafür wäre die iGPU, dort läuft seit dem 24.12.2026 nichts mehr. Vorher klären, ob sie stabil läuft: Mit dem Treiber `i915` gibt es
Berichte über Abbrüche gerade bei Bildmodellen (openvino #36404), mit `xe` nicht.

## Aufgaben für die NPU, falls das Embedding umzieht (21.12.2026)

- **Bedeutungsindex der Wikipedia:** die Einleitung jedes Artikels (5,15 Mio.) einmal einbetten und in einem
  ANN-Index ablegen (FAISS oder hnswlib). Kassandra fände Artikel dann auch nach Bedeutung, nicht nur über die
  Wörter der Volltextsuche („Berg in Afrika mit Schnee am Äquator“ → Kilimandscharo). Ergänzt die Volltextsuche
  als weitere Kandidatenquelle vor dem Reranker. Aufwand: auf der Grafikkarte grob eine Nacht (vLLM, 1 bis 9 ms je
  Einleitung), auf der NPU etwa elf Tage (0,18 s je Einleitung); 5–10 GB Speicher. Gemessen: Die Vektoren von NPU (int8) und
  Grafikkarte stimmen fast überein (Ähnlichkeit 0,997). Der Index darf also auf der Karte entstehen und die Frage von der NPU kommen.
- **Sprachnachrichten:** Whisper (OpenVINO GenAI) für Audio-Anhänge → Text → normale Kette. Auf der Arrow-Lake-NPU
  erst ausprobieren.
- **Vision:** SigLIP2-Bild-Encoder (feste Patchzahl passt zur festen Form der NPU), wenn Vision drankommt.
- **OCR** für PDF-Anhänge und Fotos von Dokumenten.
- **Gedächtnis und Bedeutungsindex verknüpfen** (21.12.2026): Turns und Themen liegen mit demselben
  Embedding auf derselben „Karte“ wie die Artikel-Einleitungen. Für die Suche im Gedächtnis selbst braucht es keinen
  ANN-Index (einige tausend Turns sind auch ohne schnell), aber die Verbindung wäre neu: Themen des Nutzers mit
  passenden Artikeln verknüpfen („Gartenprojekt“ → Hochbeet, Lärche) oder eine Frage zuerst gegen beides suchen.
