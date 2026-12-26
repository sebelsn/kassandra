# Kassandra-Neubau: Projektstruktur

Stand: 20.12.2026 · Grundlage: `grundsaetze.md`

An den Ordnern lässt sich die Schrittkette ablesen, und jede Datei hat genau eine Aufgabe. Modelle kennt nur `kassandra/modell/`. Prompts, Testfälle und Benchmark-Fragen sind Textdateien, die sich ohne Python-Kenntnisse ändern lassen.

## Aufbau

```
kassandra/
├── kassandra.beispiel.toml     Vorlage für die Konfiguration
├── geheim.beispiel.toml        Vorlage für Passwörter
├── installieren.sh
├── README.md
│
├── docs/                       Konzept, Grundsätze, Entscheidungen
├── prompts/                    Alles, was das Modell zu lesen bekommt
│   ├── persona.md              Wer Kassandra ist, wie sie schreibt
│   ├── analyse.md              Analyse-Prompt mit Beispielen
│   ├── werkzeuge.md
│   ├── grammatik_satz.md       „Schreibe diesen Satz neu“
│   ├── kurzfassung.md          Laufende Gesprächs-Kurzfassung
│   └── regeln/                 Eine Datei pro Regel: kalender.md, wetter.md, wiki.md, …
│
├── kassandra/                  Der Code
│   ├── start.py                Befehle: starten, pruefen, pruefstand
│   ├── config.py               Liest kassandra.toml, setzt Standards, prüft alles
│   ├── zustand.py              Das Formular, das durch die Schrittkette wandert
│   ├── zitate.py               Zitate aus der Wikiquote für die Wochenmail
│   │
│   ├── modell/                 Der einzige Ort, der Modelle kennt
│   │   ├── sprachmodell.py     Anfragen, JSON-Schema, Tool-Aufrufe, Denken, llama.cpp/vLLM
│   │   ├── embedding.py        Ein Vektor je Text, für das Gedächtnis
│   │   └── reranker.py
│   │
│   ├── mail/
│   │   ├── empfang.py          IMAP, Warten auf neue Mails
│   │   ├── zerlegen.py         Text, Anhänge, Conv-ID
│   │   ├── absender.py         Erlaubte Absender, SPF/DKIM
│   │   └── versand.py          Antwortmail bauen und senden
│   │
│   ├── pipeline/
│   │   ├── ablauf.py           Die Schrittkette selbst – nur die Reihenfolge
│   │   ├── befehle.py          /merke!, /wiki!, /dict! … erkennen
│   │   ├── analyse.py
│   │   ├── router.py           Liste benannter Korrekturregeln
│   │   ├── werkzeugstufe.py    Tool-Aufrufe, begrenzte Schleife
│   │   ├── kontext.py          Material + passende Regeln
│   │   ├── antwort.py          Antwortstufe
│   │   ├── direkt.py           Antworten ohne Modell (Kalender, Datum, ETF)
│   │   ├── grammatik.py
│   │   └── pruefung/           Eine Datei pro Prüfung: werte.py, kalender.py, etf.py, wiederholung.py, …
│   │
│   ├── wiki/                   zim.py, abschnitte.py, rangfolge.py – Nachschlagen (/kiwix!), kein Werkzeug fürs
│   │                           Modell, sondern eine eigene Stufe (pipeline/nachschlagen.py)
│   │
│   ├── werkzeuge/              Eine Datei pro Werkzeug: Beschreibung, Funktion, Plausibilitätsgrenzen
│   │   ├── datum.py            Datumsabstand, Wochentag, Kalenderwoche, Zeiträume
│   │   ├── zeitbezug.py        „übermorgen“, „und danach?“
│   │   ├── rechnen.py  einheiten.py  vektor.py  astro.py
│   │   ├── wetter.py  kalender.py  etf.py
│   │   ├── woerterbuch.py
│   │   └── bild.py             Platzhalter für Vision
│   │
│   ├── memory/
│   │   ├── datenbank.py        SQLite, Tabellen
│   │   ├── gespraechsstand.py  Letztes Thema, letzter Wert
│   │   ├── kurzfassung.py      Laufende Kurzfassung
│   │   ├── graph.py            Knoten, Kanten, Cluster, Vergessen
│   │   ├── abruf.py            Suchen + Reranker
│   │   └── fakten.py
│   │
│   └── protokoll/
│       ├── log.py
│       ├── mitschnitt.py       Der ganze Zwischenstand pro Mail als eine Datei
│       └── zaehler.py          Wie oft greift welche Reparatur
│
├── pruefstand/                 Selbsttest und Benchmark: Daten (der Code dazu liegt in kassandra/pruefstand/)
│   ├── faelle/                 Selbsttest: feste Fälle mit erwartetem Ergebnis (+ rohdaten/ aus den alten Experimenten)
│   ├── fragen/                 Benchmark: benchmark.md (B, 80), anschluss.md (A, 24), pool.md (P, 1.577)
│   ├── lauf.py                 Schickt Fälle oder Fragen durch die volle Pipeline, schneidet jede Stufe mit
│   ├── bewertung.py            Harte und weiche Treffer pro Antwort (aus kassandra_filter.py)
│   ├── vergleich.py            Bericht: Lauf A gegen Lauf B
│   └── listen/                 Blockliste, Whitelist für die Bewertung
│
├── deploy/                     systemd-Units: Kassandra + Beispiele für llama-server, OpenVINO

Außerhalb des Projektordners:
~/.config/kassandra/            kassandra.toml, geheim.toml
~/.local/share/kassandra/       Datenbank, Mitschnitte, Läufe, Fehlerprotokolle
```

## Die Schrittkette in `ablauf.py`

`ablauf.py` enthält nur die Reihenfolge. Fehlerbehandlung, Zeitmessung und Details liegen in den Stufen selbst.

```python
async def beantworte(mail):
    z = Zustand.neu(mail)                    # das Formular
    if await befehle.erledigt(z):  return z  # /merke! usw. ohne Modell
    await kontext_sammeln(z)                 # Gesprächsstand, Erinnerungen, Fakten, Wetter, Kalender
    await analyse.ausfuehren(z)
    router.korrigieren(z)
    await werkzeugstufe.ausfuehren(z)
    if not direkt.antworten(z):
        await antwort.ausfuehren(z)
        pruefung.alle(z)
        await grammatik.pruefen(z)
    await memory.speichern(z)
    mitschnitt.schreiben(z)
    return z
```

## Der Prüfstand

Der Prüfstand ist das wichtigste Werkzeug für Grundsatz 5 („erst messen, dann ändern“). Er vereint den alten Selbsttest und den alten Fragenlauf.

| Teil | Zweck | Ergebnis |
| --- | --- | --- |
| Selbsttest (`faelle/`) | Schnell, nach jeder Änderung: Läuft alles noch richtig? | Bestanden / nicht bestanden pro Fall |
| Benchmark (`fragen/`) | Regelmäßig mit Benchmark + Anschluss (104 Fragen), bei Modellwechseln mit dem Pool (1.577 Fragen) | Ausgabe jeder Stufe pro Frage in einer Datei |
| Bewertung | Antworten automatisch einschätzen | Harte Treffer (unbrauchbar), weiche Treffer (auffällig) |
| Vergleich | Zwei Läufe gegenüberstellen | Was wurde besser, was schlechter, welche Antworten haben sich geändert |

Neben Grammatik, Anrede und Blockliste misst die Bewertung auch die **Antwortlänge je Fragetyp**. So fällt auf, wenn ein Modell oder ein Prompt Kassandra zum „Plappermaul“ macht, wie damals beim Style-LoRA.

Ein Lauf wird mit einem Namen gespeichert (`~/.local/share/kassandra/laeufe/<name>/`), zum Beispiel `bienenelfe-denken-antwort` und `bienenelfe-denken-analyse`. `kassandra pruefstand vergleich A B` erzeugt den Bericht.

## Wohin die alten Dateien gehen

| Alt | Neu |
| --- | --- |
| `kassandra_api_main.py`, `_endpoints.py`, `_config.py` | `start.py`, `config.py` |
| `kassandra_infra_session.py` | `modell/sprachmodell.py`, `protokoll/log.py` |
| `kassandra_api_mail.py` | `mail/` (vier Dateien) |
| `kassandra_pipeline_orchestration.py` | `pipeline/ablauf.py`, `router.py`, `befehle.py` |
| `kassandra_pipeline_analysis.py`, `stmt_rules.py` | `pipeline/analyse.py`; Formregeln werden benannte Regeln im Router |
| `kassandra_pipeline_tools.py` | `pipeline/werkzeugstufe.py`; Argument-Korrekturen in den Router oder ins Werkzeug |
| `kassandra_pipeline_kassandra.py` | `kontext.py`, `antwort.py`, `direkt.py`, `grammatik.py`, `pruefung/` |
| `kassandra_calanswer.py` | `pipeline/direkt.py` |
| `kassandra_agenda.py` | `werkzeuge/kalender.py` |
| `kassandra_timefocus.py` | `werkzeuge/zeitbezug.py` |
| `kassandra_api_tools_*.py`, `_defs`, `_registry`, `_validator` | `werkzeuge/` (eine Datei pro Werkzeug) |
| `kassandra_pipeline_external.py`, `kassandra_colbert.py` | `werkzeuge/wiki/`, `werkzeuge/etf.py`, `modell/embedding.py` |
| `kassandra_api_memory.py` | `memory/` |
| `kassandra_api_cache.py` | Beim jeweiligen Werkzeug |
| `kassandra_selftest.py` | `pruefstand/` (Selbsttest) |
| `kassandra_fragenlauf.py` | `pruefstand/lauf.py` (Benchmark), ohne die Teile für Teacher und Stilversuche |
| `kassandra_filter.py`, `kassandra_filter_*.txt` | `pruefstand/bewertung.py`, `pruefstand/listen/` |
| `kassandra_eagle_logger.py` | `protokoll/mitschnitt.py` (nur der Mitschnitt der Stufen) |
| `vision_shared.py`, `css_named_colors*.py`, `kassandra_infra_vision*.py` | Bleiben in `kassandra_alt`, bis Vision kommt (siehe `vision-alt.md`) |
| `kassandra_patch.py`, `_patch_backups/` | Entfallen, Git ersetzt sie |

## Fragenkataloge

Jede Frage hat eine eindeutige Kennung: `B` Benchmark, `A` Anschluss, `P` Pool, Ketten entsprechend `BK…`, `AK…`, `PK…`. In den alten Dateien überschnitten sich die Nummern (z. B. Nr. 1001 in Benchmark und Pool mit verschiedenen Fragen). Herkunft und Zweck der Rohdaten für Testfälle stehen in `pruefstand/faelle/README.md`.
