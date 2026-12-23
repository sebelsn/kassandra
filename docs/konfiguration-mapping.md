# Kassandra: Konfiguration – alt → neu

Stand: 20.12.2026 · Grundlage: Code in `kassandra_alt` (Patch 72)

Die alte Pipeline liest **96 Umgebungsvariablen** und hat dazu rund 25 fest im Code eingetragene Pfade, Adressen und Schwellwerte. Im Neubau gibt es eine Datei `kassandra.toml` und eine Datei `geheim.toml` für Passwörter. Diese Liste ordnet jede alte Einstellung ihrem neuen Platz zu.

## Lesehilfe

| Markierung | Bedeutung |
| --- | --- |
| **E** | Einstellung: steht in der Beispielkonfiguration, wird bei der Einrichtung gesetzt oder geprüft |
| **X** | Experte: hat einen guten Standard, steht nur in der Datei, wenn man ihn ändern will |
| **–** | Fällt weg (Grund in der Bemerkung) |
| **?** | Offen, hängt von einer noch ausstehenden Entscheidung ab |
| **später** | Gehört zu einer Funktion, die erst nach dem Neubau kommt |

Neue Abschnitte in `kassandra.toml`: `[dienst]`, `[mail]`, `[sprachmodell]`, `[embedding]`, `[reranker]`, `[pipeline]`, `[analyse]`, `[tools]`, `[antwort]`, `[grammatik]`, `[memory]`, `[fakten]`, `[werkzeuge.*]`, `[vision]`, `[protokoll]`.

## Dienst

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| KASSANDRA_HOST | dienst.host | localhost | X | Nur für /health |
| KASSANDRA_PORT | dienst.port | 8000 | X | |
| `--no-memory` (Startparameter) | memory.aktiv | true | X | |
| `--logging` (Startparameter) | protokoll.ausfuehrlich | false | X | Bleibt zusätzlich als Startparameter |

## Mail

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| KASSANDRA_EMAIL | mail.adresse | – (Pflicht) | E | Alter Standard war eine echte Adresse; neu ohne Standard |
| KASSANDRA_LOGIN | mail.login | = mail.adresse | X | |
| KASSANDRA_PASSWORD | geheim.toml: mail.passwort | – (Pflicht) | E | Nie in kassandra.toml |
| ALLOWED_SENDER | mail.erlaubt | – (Pflicht) | E | Liste statt Komma-Text; leer = Dienst startet nicht |
| IMAP_HOST | mail.imap_server | – (Pflicht) | E | Alter Standard posteo.de entfällt |
| IMAP_FOLDER | mail.ordner | INBOX | E | Alter Standard war kassandra_bot |
| IMAP_TIMEOUT | mail.imap_timeout | 120 s | X | |
| SMTP_HOST | mail.smtp_server | = imap_server | E | |
| SMTP_PORT | mail.smtp_port | 465 | X | |
| SMTP_TIMEOUT | mail.smtp_timeout | 60 s | X | |
| MAIL_AUTH_MODE | mail.absender_pruefung | protokollieren | E | aus / protokollieren / streng; Empfehlung: streng |
| MAIL_PIPELINE_TIMEOUT | mail.zeitlimit | 900 s | X | Obergrenze für eine ganze Antwort |
| MAIL_LOAD_THREAD | – | – | – | War standardmäßig aus; Thread dient nur noch der Bildsuche, das regelt die Pipeline selbst |

## Sprachmodell

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| VLLM_URL + VLLM_SOCKET (fest im Code) | sprachmodell.adresse | – (Pflicht) | E | Eine Zeile: `unix:///…sock` oder `http://…` |
| KASSANDRA_BACKEND | sprachmodell.server | llamacpp | E | llamacpp / vllm; steuert nur die kleinen Unterschiede (JSON-Schema-Format, Wiederholungsstrafe) |
| KASSANDRA_MODEL, BASE_MODEL (fest) | sprachmodell.modell | – (Pflicht) | E | Ein Modell für alle Stufen; die Namen stil/tools waren LoRA-Namen |
| TOOLS_LORA_NAME (fest) | – | – | – | Keine LoRAs mehr |
| VLLM_BASE (Tokenizer-Pfad, fest) | – | – | – | Tokens zählt künftig der Modellserver (llama.cpp hat dafür einen Endpunkt) |
| – (neu) | sprachmodell.kontext | 8192 | E | Muss zur Einstellung des Modellservers passen; `pruefen` vergleicht beides |
| KASSANDRA_THINK_ANSWER | antwort.denken + antwort.denken_je_typ | low; frage/aufgabe medium, berechnung/abschluss aus | E | Denken je Stufe und Fragetyp (Entscheidung 20.12.2026); dazu analyse.denken und werkzeugstufe.denken = aus |

## Pipeline: Analyse

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| KASSANDRA_ANALYSIS_TIMEOUT | analyse.zeitlimit | 120 s | X | |
| KASSANDRA_ANALYSIS_MAX_TOKENS | analyse.max_tokens | 1024 | X | |
| KASSANDRA_ANALYSIS_REP_PENALTY | analyse.wiederholungsstrafe | 1.0 (aus) | X | Alt 1.15 gegen Schleifen des 3B-Modells; siehe reparatur-kandidaten.md |

## Pipeline: Tools

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| – (neu) | pipeline.max_tools | 2 | E | Mehrere Tools pro Frage über begrenzte Schleife |
| KASSANDRA_TOOLS_TIMEOUT | tools.zeitlimit | 120 s | X | |
| KASSANDRA_TOOLS_REP_PENALTY | tools.wiederholungsstrafe | 1.15 | X | Mit Bienenelfe neu prüfen |
| TOOL_FORCE | tools.erzwingen_wenn_verlangt | true | X | Verlangtes Tool nicht aufgerufen → einmal mit tool_choice=required |
| EXEC_RETRY2 | tools.rechen_korrekturrunde | true | X | Zweiter Versuch nach fehlerhaftem execute_python |
| MATH_ROUTE | tools.rechnen_erzwingen | true | X | Rechenaufgabe ohne Tool-Wunsch → execute_python |

## Pipeline: Antwort

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| KASSANDRA_ANSWER_TIMEOUT | antwort.zeitlimit | 120 s | X | |
| KASSANDRA_ANSWER_MAX_TOKENS | antwort.max_tokens | 2048 | X | Alt 1500; das Denken zählt mit |
| KASSANDRA_ANSWER_TEMPERATURE | antwort.temperatur | 0.3 | X | wie in der alten Pipeline |
| KASSANDRA_ANSWER_TOP_P | antwort.top_p | Modellempfehlung | X | |
| KASSANDRA_ANSWER_TOP_K | antwort.top_k | Modellempfehlung | X | |
| KASSANDRA_ANSWER_MIN_P | antwort.min_p | nicht gesetzt | X | |
| KASSANDRA_WIKI_FREQ_PENALTY | antwort.wiki_frequenzstrafe | 0.3 | X | Nur bei Wiki-Kontext |
| KASSANDRA_STRIP_BOLD | antwort.fett_entfernen | true | X | |
| KASSANDRA_TRIM_TRUNCATED | antwort.abgeschnitten_kuerzen | true | X | Bei Abbruch am letzten ganzen Satz enden |
| KASSANDRA_FOLLOWUP_PROBABILITY | antwort.rueckfrage_wahrscheinlichkeit | 0 | X | 0 = aus |
| CAL_DIRECT | antwort.direkt.kalender | true | X | Kalenderantwort ohne Modell |
| DATE_DIRECT | antwort.direkt.datum | true | X | Datumsantwort ohne Modell |
| ETF_DIRECT | antwort.direkt.etf | true | X | ETF-Antwort ohne Modell |
| ETF_HINT | antwort.etf_hinweis | true | X | |

## Grammatik

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| KASSANDRA_GRAMMAR | grammatik.modus | protokollieren | E | aus / protokollieren / korrigieren; erst messen (kassandra grammatik <lauf>), dann einschalten |
| – (fest: language_tool_python startete Java selbst) | grammatik.adresse | http://localhost:8081 | E | LanguageTool läuft jetzt als eigener Dienst (deploy/languagetool.service) |
| – | grammatik.sprache | de-DE | X | |
| – (neu) | grammatik.ignorieren_kategorien | STYLE, COLLOQUIALISMS, REDUNDANCY, REPETITIONS(_STYLE), TYPOGRAPHY, EMPFOHLENE_RECHTSCHREIBUNG | X | Gemessen 21.12.2026: dort nur Geschmack und Fehlalarme |
| KASSANDRA_GRAMMAR_RULES | grammatik.regeln | ["DE_AGREEMENT"] | X | Bewusst klein gegen Fehlalarme |
| KASSANDRA_GRAMMAR_IGNORE | grammatik.ignorieren | ["GERMAN_SPELLER_RULE", "EINHEITEN_METRISCH"] | X | |
| KASSANDRA_GRAMMAR_PICK | – | eindeutig | – | Fest: nur bei genau einem Vorschlag (der alte Standard) |
| KASSANDRA_GRAMMAR_TIMEOUT | grammatik.zeitlimit | 10 s | X | |
| KASSANDRA_GRAMMAR_LLM | grammatik.satz_neu_schreiben | – | später | Satz vom Modell neu schreiben lassen (Patch 67): erst bauen, wenn die Messung offene Fehler zeigt |
| KASSANDRA_GRAMMAR_LLM_MODEL | – | – | – | War für ein separates Modell; jetzt immer das Sprachmodell |
| KASSANDRA_GRAMMAR_LLM_MAX | grammatik.max_saetze | 2 | später | |
| KASSANDRA_GRAMMAR_LLM_TIMEOUT | grammatik.satz_zeitlimit | 15 s | später | |

## Embedding und Reranker

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| BGE_SOCKET (fest) | embedding.adresse | – (Pflicht) | E | |
| BGE_MODEL (fest) | embedding.modell | bge-m3 | E | |
| BGE_DIM (fest) | – | – | – | Wird beim Start vom Server erfragt |
| BGE_ENDPOINT, COLBERT_ENDPOINT (fest) | embedding.colbert | true | X | Pfade sind Standard; Schalter, ob der Server ColBERT-Vektoren liefert |
| – (neu) | embedding.sparse | false | X | Für hybride Suche, sobald der Server spärliche Vektoren liefert |
| RERANKER_SOCKET (fest) | reranker.adresse | – (Pflicht) | E | |
| RERANKER_MODEL (fest) | reranker.modell | bge-reranker-v2-m3 | E | |
| RERANKER_ENDPOINT (fest) | – | – | – | Standardpfad /v1/score |
| WIKI_CHUNK_BGE_TOKENIZER | wiki.tokenizer | – | E | tokenizer.json von BGE-M3; der Server zählt zwar (usage), liefert aber keine Offsets – fürs Schneiden an Satzgrenzen braucht es den Tokenizer selbst (Paket tokenizers, ohne transformers) |

## Memory

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| MEMORY_PATH (fest) | memory.datei | kassandra.db | E | Relativ zum Datenordner des Dienstes |
| CLUSTER_THRESHOLD (fest) | memory.themen_schwelle | 0.65 (alt 0.85 für „gleicher Cluster“, 0.5 für „Cluster des Nachbarn“) | X | Themen: Turn kommt zum Thema seines stärksten Nachbarn; neu: Zusammenfassung je Thema vom Modell |
| – (neu) | memory.themen / memory.themen_max_turns | true / 12 | X | |
| MEMORY_THREAD_TURNS | memory.turns | 3 (alt 4) | E | Letzte Turns des eigenen Gesprächs; klein anfangen, nach Messung erhöhen |
| MEMORY_THREAD_MAX_MIN | memory.max_minuten | 10080 (7 Tage; alt 60) | E | Gemessen 21.12.2026: nach einer Nacht kannte die Analyse den Thread nicht mehr |
| MEMORY_THREAD_MAX_CHARS | memory.max_zeichen | 4000 (alt 6000) | E | |
| MARK_AFTER_DAYS / DELETE_AFTER_DAYS (fest) | memory.langzeit_halten_tage / memory.langzeit_vergessen | 30 / 0.02 | X | Statt fester Fristen die Vergessenskurve (MemoryBank): jeder Abruf stärkt; vergessene Turns werden nicht mehr gesucht, aber nicht gelöscht |
| RECENCY_WEIGHT / SIMILARITY_WEIGHT (fest) | memory.langzeit_gewicht_aktualitaet | 0.3 | X | Reihenfolge der Kandidaten: 0,7 Ähnlichkeit + 0,3 Behalten |
| – (neu) | memory.langzeit_stichworte | 5 | X | Stichwortsuche (SQLite FTS5) als weitere Quelle für Kandidaten |
| TOP_K | memory.langzeit_max | 3 | X | Erinnerungen aus anderen Gesprächen |
| MEMORY_SEED_COUNT | memory.langzeit_kandidaten | 10 | X | So viele ähnlichste Turns bekommt der Reranker |
| NOVELTY_THRESHOLD | memory.langzeit_min_aehnlichkeit | 0.5 | X | Darunter: neues Thema, kein Reranker-Aufruf |
| RERANK_MIN_SCORE | memory.langzeit_min_bewertung | 0.3 | X | Der Reranker bewertet jetzt gegen Thema und Begriffe der Analyse (läuft danach), nicht gegen die Originalfrage |
| – (neu) | memory.langzeit | true | E | Langzeitsuche an/aus |
| RERANK_MIN_SCORE_OWN, Thread-Garantie | – | – | – | Entfällt: das eigene Gespräch deckt gespraechsstand.py ab (letzte Turns + Kurzfassung) |
| NOVELTY_THRESHOLD (Kanten anlegen), MEMORY_MAX_EDGES | memory.langzeit_kante | 0.5 | X | Graph: Kante ab dieser Ähnlichkeit, höchstens 5 je Turn |
| GRAPH_HOP_MIN_WEIGHT | memory.langzeit_kante | 0.5 | X | Nachbarn der ähnlichsten Turns kommen mit zum Reranker |
| MEMORY_RERANK_CANDIDATES, Chunk-Werte | – | – | – | Entfällt: Kandidaten über langzeit_kandidaten/-stichworte; statt Zerlegen zwei Vektoren je Turn |
| – (neu) | memory.kurzfassung | true | E | Kurzfassung der Turns, die aus dem Fenster fallen: Frage + Kern der Antwort, ohne Modellaufruf |
| – (neu) | memory.kurzfassung_zeichen | 1500 | X | |
| – (neu) | memory.kurzfassung_tage | 7 | X | So lange gehört die Kurzfassung zum Gespräch (Mail-Threads über Tage) |
| KASSANDRA_FOCUS_TTL | memory.zeitfokus_minuten | 30 | X | |

## Fakten

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| – (neu) | fakten.aktiv | true | E | Befehle und Fakten im Kontext |
| KASSANDRA_AUTO_FACTS | fakten.auto | log (alt: off) | E | aus / log / an; erst messen, dann einschalten |
| FACTS_MAX_ACTIVE | fakten.max | 60 | X | |
| FACTS_TOP_K | fakten.auswahl | 3 | X | Auswahl jetzt mit dem Reranker statt Embedding-Ähnlichkeit |
| FACTS_ALL_MAX | fakten.alle_bis | 6 | X | |
| FACTS_MIN_SIM | – | – | – | Entfällt: der Reranker sortiert, Fakten brauchen kein gespeichertes Embedding |

## Werkzeuge

Abweichend von der ersten Planung ist `[werkzeuge]` ein flacher Abschnitt (keine Unterabschnitte je Werkzeug). Wiki und Wörterbuch kommen mit dem Baustein Wiki.

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| DEFAULT_CITY (fest) | werkzeuge.heimatort | Berlin | E | Wetter ohne Ortsangabe |
| Koordinaten Berlin 52.52/13.40 (fest, astro) | werkzeuge.breite / werkzeuge.laenge | 52.52 / 13.40 | E | Sonnen- und Mondzeiten; `pruefen` warnt, wenn sie nicht zum Heimatort passen |
| WEATHER_CACHE_SECONDS | werkzeuge.wetter_cache_s | 3600 | X | |
| CALENDAR_PATH | werkzeuge.kalender | leer = aus | E | Ohne Pfad gibt es kein calendar_get |
| – (neu) | werkzeuge.etf | true | E | Braucht das Paket yfinance (`pip install 'kassandra[etf]'`) |
| ETF_FRESH_SECONDS | werkzeuge.etf_frisch_s | 1800 | X | |
| ETF_MAX_QUERIES | – | – | – | Gehörte zum /etf!-Befehl mit mehreren Symbolen; kommt ggf. mit den Befehlen |
| ZIM_PATH | wiki.zim | leer = kein /kiwix! | E | |
| WIKI_CHUNK_SIZE_BGE, WIKI_CHUNK_OVERLAP_BGE, WIKI_CHUNK_MIN_FILL | wiki.abschnitt_tokens, wiki.ueberlappung, wiki.min_fuellung | 500, 0.2, 0.7 | X | höchstens 510 (NPU: 512 inkl. 2 Sonderzeichen) |
| COLBERT_CANDIDATES, WIKI_PREFILTER_TOP | wiki.colbert_kandidaten, wiki.vorauswahl | 15, 5 | X | |
| WIKI_EXPLICIT_MIN_SCORE | wiki.min_bewertung | 0.005 | X | |
| – (fest 3) | wiki.abschnitte | 3 | X | |
| WIKI_CHUNK_TOKENIZER, WIKI_CHUNK_SENTENCES, COLBERT_ENABLED, WIKI_QUERY_ENRICH (Schalter) | – | – | – | Immer an: BGE-Zählung, Satzgrenzen, ColBERT (über embedding.colbert), angereicherte Suchfrage |
| WIKI_BACKEND, WIKTIONARY_ZIM_PATH, WIKI_LIGHT_*, WIKI_LIGHT_MIN_SCORE | später: [wiki] | – | später | /wiki! online, /dict!, impliziter Modus |
| WIKI_CACHE_TTL, ETF_CACHE_TTL, CACHE_SIZE (fest) | – | – | – | Zwischenspeicher je Werkzeug im Code |

## Vision

Vision kommt im Neubau zunächst nicht vor (siehe `vision-alt.md`). Der Platz in der Pipeline ist angelegt, aber leer. Alle Einträge hier gelten erst, wenn er gefüllt wird. Geplant ist zuerst OCR.

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| – (neu) | vision.modus | aus | E | aus / ocr; später eventuell beschreibung |
| VISION_MAX_IMAGE_MB | vision.max_mb | 25 | X | Gilt für jede spätere Lösung |
| VISION_MAX_IMAGE_MPIX | vision.max_megapixel | 100 | X | Gilt für jede spätere Lösung |
| IMAGE_RECALL_HOURS | vision.bild_merken_stunden | 24 | X | Bild der Konversation für Folgemails |
| VISION_TIMEOUT_S | vision.zeitlimit | 120 s | später | |
| VISION_MAX_TOKENS | vision.max_tokens | 800 | später | Nur bei Bildbeschreibung durch ein Modell |
| – (neu) | vision.adresse | – | später | Falls ein Vision-Modell als eigener Dienst läuft |
| YOLOE_CHECKPOINT_PATH | vision.yoloe | – | später | Nur falls Objektzählung zurückkommt |
| VISION_ENCODER_PATH | – | – | – | SigLIP2 gehörte zum Granite-Vision-LoRA |
| VISION_DEVICE, VISION_DTYPE | – | – | – | Gehörten zum lokal geladenen Encoder |
| VISION_SCORE_MODE, VISION_SCORE_LOW, VISION_SCORE_HIGH | – | – | – | Ästhetik-Score kam vom LoRA |
| VISION_ADAPTER_DIR, VISION_LORA_NAME (fest) | – | – | – | Keine LoRAs mehr |

## Protokoll und Diagnose

| Alt | Neu | Standard | Art | Bemerkung |
| --- | --- | --- | --- | --- |
| KASSANDRA_TRACE_FILE | protokoll.ablauf_datei | – | X | Leer = aus |
| KASSANDRA_TRACE_MAX_MB | protokoll.ablauf_max_mb | 20 | X | |
| KASSANDRA_ERROR_LOG_DIR | protokoll.fehler_ordner | daten/fehler | X | Immer aktiv |
| KASSANDRA_ERROR_LOG_MAX_MB | protokoll.fehler_max_mb | 20 | X | |
| KASSANDRA_PROMPT_DUMP | protokoll.prompts_datei | – | X | Leer = aus; wichtig zum Verbessern der Prompts |
| KASSANDRA_STAGE_DUMP | protokoll.mitschnitt | true | E | Umgesetzt als ein JSON je Mail mit dem ganzen Formular (alle Stufen, Kontext, Eingriffe) unter mitschnitte/ |
| – (neu) | protokoll.aufbewahren_tage | 90 | X | Ältere Mitschnitte löscht der Dienst beim Start |
| KASSANDRA_DUMP_TAG | – | – | – | Wird Parameter von `kassandra selbsttest` |
| KASSANDRA_EAGLE_LOG, _LOG_DIR, _LOG_MAX_MB | – | – | – | Sammelte Trainingsdaten; ohne eigenes Training nicht mehr nötig |

## Zusammenfassung

| Art | Zeilen in dieser Liste |
| --- | --- |
| E – Einstellung in der Beispielkonfiguration | 28 |
| X – Experte, mit Standard | 72 |
| – – fällt weg | 12 (rund 20 alte Werte) |
| ? – offen (Tokenizer) | 1 |
| später – erst mit Vision | 4 |

Manche Zeilen fassen mehrere alte Werte zusammen.

Davon sind nur etwa 12 wirklich Pflicht, ohne die der Dienst nicht startet: Mail-Adresse, Passwort, erlaubte Absender, IMAP-Server, Adresse und Name des Sprachmodells, Adressen von Embedding und Reranker, Wetter-Stadt sowie (falls genutzt) Kalenderpfad und ZIM-Dateien.

## Geänderte Standards gegenüber alt

- Keine persönlichen Daten mehr als Standard (Mail-Adresse, Mail-Server, Ordner).
- Wiki-Quelle standardmäßig kiwix statt online.
- Grammatik standardmäßig korrigieren statt nur protokollieren.
- Pfade relativ zu einem Datenordner des Dienstes statt fest unter `/ai_data/…`.
- Sampling der Antwortstufe aus der Modellempfehlung statt fester Werte.
