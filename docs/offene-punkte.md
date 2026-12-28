# Offene Punkte

Nur was heute schiefgehen kann oder noch zu messen ist. Neues für später steht in `ideen.md`. Erledigtes fliegt raus, Git behält es.

**Bremse:** Neuer Code nur, wenn etwas ausgerechnet wird oder derselbe Fehler im Alltag zweimal vorkommt.

## Zu beheben

Nach Dringlichkeit.

### 1. Lange Gespräche verlieren die Mitte

Ab dem vierten Turn sieht Kassandra ältere nur als Kurzfassung (1500 Zeichen: der erste Turn und die jüngsten). Was dazwischen liegt, fehlt ganz,
denn die Langzeitsuche lässt das laufende Gespräch aus. Außerdem bleibt der erste Turn immer stehen, auch wenn er längst erledigt ist.
**Idee:** aus dem Fenster gefallene Turns des eigenen Fadens mitsuchen. Erst in einem langen Gespräch ansehen.

### 2. Gemerkter Wohnort gilt nicht für Sonnenzeiten

Ein mit `/merke!` gesetzter Wohnort gilt für Wetter und `city_distance`, `astro` rechnet weiter mit `[werkzeuge] breite/laenge`. **Idee:** die
Koordinaten über die Ortssuche holen.

## Zu messen

- **Denkstufe für „frage“ auf low?** `planung.md` (12 Fragen) lief am 28.12.2026 zweimal je Stufe: richtig von 24 waren low 20, medium 19, high 19, bei
  8, 10 und 18 Sekunden je Antwort. Mehr Denken bringt also nichts. Offen ist nur die Entscheidung. „aufgabe“ kam nicht vor und ist nicht gemessen.
- **Analyse wählt zu wenig Werkzeuge:** Im selben Lauf fehlte bei PL106 (Ausflug) in 6 von 6 Läufen der Kalender, bei PL111 (Wetter am ersten Arbeitstag)
  in 3 von 6 jedes Werkzeug. Das ist der größte verbliebene Hebel bei Planungsfragen.
- **Prüfrunde statt Flickstelle:** `[werkzeugstufe] denken = "low"` gegen „aus“, dazu die allgemeine Frage „Reicht das Material, oder fehlt etwas?“.
  Hilft das, kann `_wetter_ergaenzen` weg.
- **Regeln ohne Beleg:** nacheinander mit `--ohne-regel` prüfen und streichen, was nicht fehlt. Die Analyse ist gemessen, Werkzeugwahl und
  Antwortregeln noch nicht.
- **Sampling:** Herstellerwerte gegen 0.3, siehe `bienenelfe.md`.
- **Nachschlagen:** Die Schwelle 0,5 für weitere Artikel bei einer einzelnen Frage ist geschätzt. Die Schwelle 0,3 für den Hintergrund ist knapp: falsche
  Artikel bis 0,297, richtige ab 0,328.

## Zu beobachten

Erst handeln, wenn es sich im Alltag wiederholt.

**Ton**

- **„Ich bin Kolibri 1.1“** statt Kassandra auf „Wer bist du?“ (NM101): 4 von 6 Läufen.
- **Wochenmail:** Seit dem 28.12.2026 steht das Material Tag für Tag da, das Wetter als Bericht für die ganze Woche. Bleibt die Woche in den echten Mails in der richtigen Reihenfolge?
  „mit nichts eingetragenem Termin“ kommt noch selten vor, ebenso „eine Stunde und eine halbe Stunde“ (der Code könnte „anderthalb Stunden“ schreiben).
- **Listenverbot der Persona:** Auf die Bitte um ein Layout und ein Konzept beschrieb sie Spalten in Fließtext.
- **Bemerkt, aber nicht gesagt:** Der Nutzer kündigte vier Dinge an und nannte drei. Im Denken fiel es ihr auf, in der Antwort erfand sie das vierte.
- Zu viel Zustimmung („Genau so ist es“), Einschränkungen fehlen. Lösung: ein Satz in `prompts/persona.md`, vorher und nachher
  mit denselben Fragen vergleichen.
- Auf die Frage nach dem Regenschirm folgen auch Wind und Millimeter.

**Nachschlagen**

- **Mehrdeutige Namen ohne Zusatz:** Bei „Strauß, Star und Kranich“ las Kassandra über das Wappentier (0,934). Die Analyse müsste „Strauß (Vogel)“
  nennen, wie bei „Merkur (Planet)“. Eine Schwelle hilft hier nicht.
- **Spitznamen:** Es hängt am Zusatz der Analyse. „Ente (Auto)“ bewertet den Citroën 2CV mit 0,025, „Ente (Citroën 2CV)“ mit 0,599.
- **Zusammengeschriebene Titel:** „ExMachina“ fand „Ex Machina (Film)“ nicht. Lösung: der Analyse sagen, dass sie Namen üblich schreibt.
- **Irrtum in der Frage:** Der Nutzer nannte zu einer Person die falsche Firma, Kassandra fand jemand anderen dort und bestätigte ihn. Besser:
  sagen, was gefunden wurde, und nachfragen.
- **Erfundenes außerhalb des Auszugs:** Der Hintergrund schützt nur, was er enthält. Beispiele: ein Autowerk „seit den 1960er Jahren“, ein Käfer mit
  vier Türen.

**Werkzeuge**

- **Zeitangaben:** Welche versteht `_zeitbezug.py` nicht? Wird aus „nichts eingetragen“ ein „frei“?
- **Entfernung auf Reisen:** „Ich fahre morgen nach München“ bekam die Luftlinie ohne Hinweis auf den längeren Fahrweg. Lösung: „Sag das dem Nutzer“ im
  Werkzeugtext, das half beim Zeitkonto.
- **ETF:** IE00B4L5Y983 wurde zur Notierung in London aufgelöst statt zu Xetra. `etf.py` bevorzugt Xetra, die Suche nannte es wohl nicht.
- **Zeitkonto:** Krankheit über sechs Wochen ist nicht abgebildet. Dann den Kontostand neu eintragen.

**Länge**

- **Niemand prüft die Summe** aus Mail, Verlauf, Erinnerungen, Artikeln und Werkzeugen. Über 8192 Tokens gäbe es nur eine Entschuldigung. Jeder
  Modellaufruf hat sein eigenes Fenster. Gemessen am 27.12.2026 an 158 echten Mails, größte Summe aus Gelesenem und Geschriebenem: Antwort 3524,
  Analyse 3142, Werkzeuge 3131 (nur 5 Fälle). Nach jeder neuen Quelle wieder messen (`pruefstand/kontext_messen.py`). Wird es eng: `kontext.py` kürzt nach Rang, zuerst
  Hintergrund und Erinnerungen, Werkzeugergebnisse zuletzt.
- **Lange Antworten:** Die längste brauchte mit Denken 1948 von 2048 erlaubten Tokens.
