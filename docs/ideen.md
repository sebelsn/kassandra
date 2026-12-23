# Ideen für später

Sammlung von Ideen, die beim Neubau noch nicht umgesetzt werden. Jede Idee mit Herkunft und dem Baustein, zu dem sie gehört.

## Reihenfolge (23.12.2026)

1. Wochenmail, 2. Veröffentlichung vorbereiten, 3. Vision. Nacheinander, nicht nebeneinander.

## Wochenmail (gebaut 23.12.2026, Ton noch nicht geprüft)

`pipeline/lage.py` rechnet (Termine im Bezug zur Schicht, Frost und Glätte auf dem Weg), `pipeline/wochenmail.py` formuliert.
Dieselbe Lage liefert den stillen Hintergrund (Regel `situation`): Wetter und Termine von heute und morgen, nur bei Gesprächen
und Abwägungen ohne Werkzeug. Offen: Ton prüfen, Wirkung des Hintergrunds mit `--ohne-regel situation` vergleichen.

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

## Vision

Siehe `vision-alt.md`. Erste Ausbaustufe: OCR.

Weg aus der Zeit mit Mistral 7B: Ein kleines Vision-Modell als eigene Station bekommt das Bild UND eine Kopie der Frage. So
notiert es, wonach gefragt ist, statt alles gleichmäßig zu beschreiben. Das Hauptmodell sieht nur diese Notiz.

## Aufgaben für die NPU, falls das Embedding auf die iGPU zieht (21.12.2026)

- **Bedeutungsindex der Wikipedia:** die Einleitung jedes Artikels (5,15 Mio.) einmal einbetten und in einem
  ANN-Index ablegen (FAISS oder hnswlib). Kassandra fände Artikel dann auch nach Bedeutung, nicht nur über die
  Wörter der Volltextsuche („Berg in Afrika mit Schnee am Äquator“ → Kilimandscharo). Ergänzt die Volltextsuche
  als weitere Kandidatenquelle vor dem Reranker. Aufwand: etwa elf Tage NPU im Hintergrund (0,19 s je Einleitung),
  fortsetzbar; 5–10 GB Speicher; Fragen bettet das Embedding auf der iGPU ein.
- **Sprachnachrichten:** Whisper (OpenVINO GenAI) für Audio-Anhänge → Text → normale Kette. Auf der Arrow-Lake-NPU
  erst ausprobieren.
- **Vision:** SigLIP2-Bild-Encoder (feste Patchzahl passt zur festen Form der NPU), wenn Vision drankommt.
- **OCR** für PDF-Anhänge und Fotos von Dokumenten.
- **Gedächtnis und Bedeutungsindex verknüpfen** (21.12.2026): Turns und Themen liegen mit demselben
  Embedding auf derselben „Karte“ wie die Artikel-Einleitungen. Für die Suche im Gedächtnis selbst braucht es keinen
  ANN-Index (einige tausend Turns sind auch ohne schnell), aber die Verbindung wäre neu: Themen des Nutzers mit
  passenden Artikeln verknüpfen („Gartenprojekt“ → Hochbeet, Lärche) oder eine Frage zuerst gegen beides suchen.
