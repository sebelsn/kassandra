# Herkunft: Was aus der alten Kassandra stammt

Stand 22.12.2026. Steht hier statt in Code-Kommentaren. Die alten Dateien liegen in `kassandra_alt`, Stand Patch 72.

| Neu | Alt | Was sich geändert hat |
| --- | --- | --- |
| dienst.py, mail/ | kassandra_api_mail.py | Gespräch weiter über die Kennung im Betreff |
| befehle.py | handle_fact_command (kassandra_api_memory.py, Patch 42–45) | |
| pipeline/analyse.py, prompts/analyse.md | kassandra_pipeline_analysis.py | mehrere Werkzeuge statt einem, Felder gegenstaende und wort |
| prompts/werkzeuge.md | kassandra_pipeline_tools.py | ein Feld zeitraum |
| prompts/persona.md | DEFAULT_SYSTEM_PROMPT (kassandra_api_config.py) | nur der Teil vor „Text in eckigen Klammern“ |
| prompts/regeln/ | _RULES_NEW (kassandra_pipeline_kassandra.py) | eine Datei je Regel, ohne Platzhalter |
| pipeline/grammatik.py | Patch 66 | Rechtschreibung meldete vor allem Fachwörter und ist aus |
| pipeline/nachschlagen.py, wiki/ | kassandra_api_tools_kiwix.py, _wiki_round1_round2, _best_chunks_text, _bge_sentence_chunks | ohne Nomen-Heuristik; Vorfilter, Begriffsklärung, zwei Gegenstände neu |
| wiki/woerterbuch.py | kassandra_api_tools_wiktionary.py | ganzer deutscher Eintrag statt 900 Zeichen |
| werkzeuge/datum.py | kassandra_api_tools_dates.py | „heute“ ist die Zeit der Mail |
| werkzeuge/rechnen.py, einheiten.py, vektor.py | kassandra_api_tools_math.py | Rechnung in frisch gestartetem Prozess (spawn statt fork) |
| werkzeuge/wetter.py | kassandra_api_tools_weather.py (Einordnung Patch 54, Regencode Patch 53) | Heimatort aus der Config |
| werkzeuge/kalender.py | kassandra_api_tools_calendar.py | ein Feld zeitraum, Einteilung der Tage |
| werkzeuge/astro.py, _bahnen.py | kassandra_api_tools_astro.py, kassandra_astro_orbit.py | Datum und Ort wählbar |
| werkzeuge/etf.py | kassandra_api_tools_etf.py | normales Werkzeug statt nur /etf! |
| memory/fakten_auto.py | kassandra_api_memory.py (Patch 46/48) | |
| memory/graph.py, themen.py, staerke.py | Kanten und Cluster in kassandra_api_memory.py | Themen mit Zusammenfassung; Vergessenskurve statt fester Fristen von 30 und 90 Tagen |

Neu ohne Vorbild: werkzeuge/entfernung.py, _feiertage.py, _zeitbezug.py, zeitkonto.py, wiki/vorfilter.py, regeln.py.
