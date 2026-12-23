# Reparaturen: Kandidaten zum Zurückholen

Nach Grundsatz 1 übernimmt der Neubau alte Reparaturen nicht automatisch. Diese Liste hält fest, was weggelassen wurde, woher es stammt und woran man im Prüfstand erkennt, dass es gebraucht wird. Kommt eine Reparatur zurück, dann als benannte Regel mit Zähler (Grundsatz 3 und 4), und sie wird hier als „zurück“ markiert.

## Analyse-Stufe

| Reparatur (alt) | Herkunft | Wofür | Anzeichen im Prüfstand | Status |
| --- | --- | --- | --- | --- |
| Fehlende Kommas im JSON ergänzen | `_repair_missing_commas`, analysis | Grammatik-Backend ließ Kommas aus | Analyse-Fehler „kein gültiges JSON“ | weggelassen: Schema wird jetzt erzwungen |
| Abgeschnittenes JSON nach „tools“ vervollständigen | `_repair_truncated_after_tools`, analysis | 3B-Modell geriet in Leerzeichen-Schleifen | Analyse-Fehler mit „abgeschnitten“ | weggelassen |
| Zweiter Versuch mit Wiederholungsstrafe 1.1 | Patch 40, orchestration | Wortschleifen im JSON | wie oben | weggelassen |
| Wiederholungsstrafe 1.15 | Patch 39 | Wortschleifen bei Greedy-Decoding | Schleifen in begriffe/thema | weggelassen: `[analyse] wiederholungsstrafe = 1.0`, einstellbar |
| Typ nach Satzform korrigieren (Aussage, Dank, Bitte, Fragewort) | `stmt_rules.correct_typ`, Patch 22/41 | 3B erkannte Aussagen und Dank nicht | Aussagen/Dank im Benchmark (Abschnitt 5) mit falschem typ | weggelassen. Benchmark 20.12.: Aussagen und Dank richtig; 1 Treffer für den Teil „Frage mit Fragewort ist nicht bewertung“ („Hast du Hobbys?“ → bewertung). Beobachten. |
| Bei Dank erfundene Tools leeren | Patch 41 | 3B forderte bei „Danke“ Wetter an | typ abschluss mit tools | weggelassen |
| Zahlwörter vor der Analyse in Ziffern umwandeln | `_numwords_for_calc`, orchestration | 3B rechnete mit „dreihundert“ schlecht | Rechenfragen mit Zahlwörtern falsch eingeordnet oder falsche Tool-Argumente | weggelassen |

## Messungen

Einzelne Läufe enthalten Kalender und Zeitkonto des Nutzers und liegen deshalb in `notizen/`, außerhalb von Git. Was daraus
folgt, steht in `bienenelfe.md` und als `warum` in `regeln.toml`.

## Werkzeugstufe

| Reparatur (alt) | Herkunft | Wofür | Anzeichen im Prüfstand | Status |
| --- | --- | --- | --- | --- |
| Verlangtes Tool ohne Aufruf → Wiederholung mit tool_choice=required | `TOOL_FORCE`, pipeline_tools | 3B rechnete lieber selbst | Fehler „kein Tool-Aufruf, obwohl verlangt“ | ersetzt: erste Runde ist immer `required`, weil die Analyse den Bedarf schon festgestellt hat |
| Korrekturrunde nach fehlerhaftem execute_python | `EXEC_RETRY2`, pipeline_tools | Syntaxfehler im Code | Eingriff `werkzeuge.korrekturrunde` | ersetzt: Fehler geht als Tool-Nachricht zurück, nächste Runde `required`; wird gezählt |
| Relative Datumsangaben in Tool-Argumenten neu berechnen | `_fix_relative_dates`, `_fix_date_diff`, `_plain_day`, `resolve_relative_dates` | 3B rechnete „morgen“ oder „Weihnachten“ falsch in Daten um | falsche Daten in date_diff/date_info-Argumenten bei relativen Angaben | weggelassen |
| Kalenderwoche bei date_week_range nachkorrigieren | `_fix_kw_week_range` | „KW 44“ landete in date_week_range | KW-Fragen mit falschem Zeitraum | weggelassen |
| Wetter: ungültigen Ort ersetzen, Ort retten, letzten Ort merken | `_guard_weather_city`, `_rescue_city`, `_CITY_PLACEHOLDERS`, `_last_city` | Modell schrieb „heute“ oder „Stadt“ als Ort | Fehler „Ort … nicht gefunden“ mit Zeitwörtern als Ort | weggelassen; ein leerer Ort nimmt jetzt den Heimatort (Standardwert, keine Reparatur) |
| Wetter: Retry mit Standardstadt, wenn Ort nicht gefunden | `_run_tool`, pipeline_tools | falscher Ortsname | Fehler „Ort … nicht gefunden“ | weggelassen |
| Astro: Sonnenauf-/untergang erzwingen | `_fix_astro_sun` | Sonnenzeiten gab es nur für heute | Sonnenfragen ohne Zeiten | ersetzt: astro hat jetzt einen Parameter `date` |
| Wetter-Anschlussfragen („und morgen?“) | `_weather_focus_followup` | Ort/Zeitraum aus dem Vorturn übernehmen | Anschlussfragen in Wetter-Ketten mit falschem Ort | offen, gehört zum Gesprächsstand (Memory) |
| Kalender: KW ohne Jahr = aktuelles Jahr, Einzeldatum = ein Tag, vertauschte Daten | Patch 10/32 | Fehlbedienung durch 3B | – | übernommen als normales Verhalten des Werkzeugs, keine Reparatur |

Weitere Änderungen der Werkzeugstufe gegenüber alt:
- Ergebnisse gehen als echte Tool-Nachrichten (`role: tool`) zurück statt als Nutzertext „[Tool-Ergebnis: …]“.
- Höchstens `max_tools + 1` Runden statt fest 3.
- Das Werkzeug `calculate` entfällt; es stand in der alten Liste, wurde von der Analyse aber nie angefordert. `execute_python` deckt es ab.
- „Heute“ kommt aus der Zeit der Mail, nicht aus `date.today()`.
- `date_next_weekday`: Zahl `weeks_ahead` statt Schalter `next_week` („Mittwoch in zwei Wochen“, Fund vom 20.12.2026).
- `etf` ist ein normales Werkzeug (vorher nur über `/etf!`), optional mit dem Paket yfinance.
- Heimatort und Koordinaten an einer Stelle (`[werkzeuge]`), vorher Berlin zweimal fest im Code.

## Antwortstufe

| Reparatur (alt) | Herkunft | Wofür | Anzeichen im Prüfstand | Status |
| --- | --- | --- | --- | --- |
| Platzhalter {WERT}, {RICHTUNG}, {WOCHENSTART}, {WOCHENENDE} + Ersetzen durch Python | pipeline_kassandra | 3B schrieb Zahlen und Daten falsch ab | Antwort enthält eine andere Zahl/ein anderes Datum als das Werkzeug | weggelassen; Regel „Zahl genau übernehmen“ |
| Zahlen-/Datumsabgleich mit Korrektur-Wiederholung | `_answer_matches_tool_value`, Datums- und Listen-Check | wie oben | wie oben | weggelassen; Kandidat für eine Prüfung (`pruefung/werte.py`), zuerst als reine Messung |
| Wetter: Zahlen-Abgleich, Ersatzantwort bei Weigerung | `_weather_mismatch`, `_wx_refused`, `_wx_fallback`, `_wx_dates_fix` | 3B erfand Werte oder behauptete, keinen Zugriff zu haben | Wetterzahlen in der Antwort ≠ Werkzeug; „kein Zugriff“ | weggelassen |
| ETF: Zahlen-Abgleich, Ersatzantwort | `_etf_mismatch`, `_etf_missing`, `_etf_fallback` | wie oben | Kurs in der Antwort ≠ Werkzeug | weggelassen |
| Direktantworten ohne Modell (Kalender, Datum, ETF) | `_cal_direct_answer`, `_date_info_direct`, `_date_next_direct`, `_etf_direct_answer`, kassandra_calanswer.py | Termine und Kurse zuverlässig ohne 3B | Kalenderantworten mit falschen Tagen/Uhrzeiten | weggelassen; geplant als `pipeline/direkt.py`, falls nötig |
| Wiederholungsschleife am Antwortende abschneiden | `_trim_repetition_loop` | „physisch physisch physisch …“ | Wortschleifen | weggelassen |
| Wiederholungswächter (Antwort ≈ frühere Antwort) | `_repeat_check`, `_blocks_reply` | 3B schrieb frühere Antworten ab | kommt mit dem Memory | offen |
| Klammern/Labels aus dem Material entfernen | `_strip_wrapping_brackets`, `_unbracket`, `bracket_strip_stats` | „[Kalender: …]“ in der Antwort | Labels oder Überschriften aus dem Material in der Antwort | weggelassen |
| LaTeX entfernen, ISO-Daten ausschreiben, doppelte Werte entfernen | `_strip_latex`, `_iso_dates_to_text`, `_dedupe_value_sentences`, `_dedupe_paren_dates` | Format-Ausrutscher | LaTeX, „2026-12-21“ oder doppelte Zahlen in Antworten | weggelassen |
| Frage bei Rechenergebnis umformulieren („nur als Kontext, NICHT selbst lösen“) | stage_kassandra | 3B rechnete trotz Ergebnis neu | Antwort rechnet neu | weggelassen; Regel `rechnung.md` |
| **Fettschrift entfernen** | Patch 65 | Mail ist reiner Text | – | **übernommen**, Eingriff `antwort.fett_entfernt` |
| **Abgeschnittene Antwort am Satzende beenden** | Patch 65 | max_tokens erreicht | – | **übernommen**, Eingriff `antwort.abgeschnitten_gekuerzt` |

Weitere Änderungen der Antwortstufe gegenüber alt:
- Systemprompt = nur die Persona (immer gleich, für den Prompt-Cache); Zeit, Material, Regeln und Frage stehen in der Nutzernachricht.
- Neue Regel `fehler.md`: Werkzeugfehler ehrlich nennen, ohne die technische Meldung zu zitieren.
- Ein fehlgeschlagener Werkzeugaufruf, der in einer Korrekturrunde behoben wurde, kommt nicht mehr ins Material.
- `max_tokens` 2048 statt 1500, weil das Denken mitzählt.
