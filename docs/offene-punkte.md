# Offene Punkte

Bekannte Probleme, deren Ursache gefunden, aber noch nicht behoben ist. Anders als `ideen.md` (Neues für später)
geht es hier um Dinge, die heute schon schiefgehen können. Jeder Punkt mit Befund, Ursache und Lösungsidee.
Einzelne Messläufe liegen in `notizen/`, außerhalb von Git.

## 1. Zeitangaben in den Werkzeugen (Kalender, Wetter) – umgebaut und gemessen 22.12.2026

**Befund:** Der Kalender hatte sieben Felder für einen Zeitraum; das Modell füllte mehrere zugleich (22.12.: 5 von 5
Fragen). Folge: kein Ergebnis und trotzdem eine selbstsichere Antwort („du musst grundsätzlich nicht arbeiten“).

**Umbau:** Ein Textfeld `zeitraum` für Kalender und Wetter, ausgewertet in `werkzeuge/_zeitbezug.py`; die
Zwischenlösungen in `kalender.py` und `wetter.py` sind weg. Jeder Tag wird anhand von Stichworten in Titel und Notiz
als DIENST, FREI oder „nichts eingetragen“ ausgewiesen (`kalender-stichworte.txt`). Fehlgeschlagene Werkzeuge stehen
im Kontext als „NICHT VERFÜGBAR“ statt unter „verbindlich“.

**Beim Messen beobachten:** Welche Zeitangaben versteht `_zeitbezug` nicht? Übernimmt die Antwort „nichts
eingetragen“, statt daraus „frei“ zu machen?

### 1b. Zeitkonto (gebaut und gemessen 22.12.2026, 8/8)

`werkzeuge/zeitkonto.py` rechnet aus Kontostand (`zeitkonto.txt`) und Schichten aus, wann genug zum Abbummeln zusammen
ist. Katalog: `pruefstand/fragen/zeitkonto.md`. Nicht abgebildet: Krankheit über sechs Wochen (keine Gutschrift mehr);
dann den Kontostand neu eintragen. Brückentag zählt null, der nachgeholte Samstag wie ein normaler
Arbeitstag.

### 1a. Bewegliche Feiertage (gemessen 21.12.2026, gebaut 22.12.2026)

**Erledigt:** `werkzeuge/_feiertage.py` (Osterformel, abhängige und feste Feiertage), `datum_lesen()` versteht die
Namen – gilt damit auch für Wetter und Kalender. Tool-Beschreibungen sagen „als Wort übergeben, nie selbst
ausrechnen“. Katalog `feiertage.md` (FT) zum Messen.

„Wie viele Tage sind es noch bis Ostern?“ – zwei Läufe, zwei falsche Antworten (4. und 5. April 2027 statt
28. März; einmal 97 Tage richtig, aus Glück). Das Modell setzt das Datum selbst in date_diff ein. Lösung an einer
Stelle: werkzeuge/datum.py erkennt Feiertage als Datumsangabe (Ostern über die Gaußsche Osterformel, davon
abhängig Karfreitag, Ostermontag, Christi Himmelfahrt, Pfingsten, Fronleichnam; feste wie Heiligabend, Silvester,
Tag der Deutschen Einheit), und die Tool-Beschreibung sagt, dass man sie als Wort übergeben kann. Gehört zum Umbau
der Zeitangaben (Punkt 1).

## 2. Planungsfragen fehlen im Benchmark

**Befund:** `benchmark.md` hat eine Frage vom Typ `frage` und keine `aufgabe`. Genau dort hat Denkstufe „medium“
den klaren Unterschied gemacht (Zahnarzttermin im Februar mit Schichtplan und Praxiszeiten), gemessen nur von Hand.
Die Standardtabelle (`[antwort] denken_je_typ`: frage/aufgabe = medium) ist dafür also nicht belegt.

**Lösungsidee:** Einen Abschnitt mit Planungsfragen ergänzen, die Kalender, Fakten und Abwägung verbinden
(„Wann passt im Februar ein Zahnarzttermin?“, „An welchem freien Tag nächste Woche wird es trocken?“), und
low gegen medium messen. Sinnvoll erst nach Punkt 1, sonst misst man vor allem die Kalender-Fehler mit.

**Stand 22.12.2026:** Katalog `pruefstand/fragen/planung.md` (12 Fragen) geschrieben und einmal gemessen: low 6/12, medium 4/12
richtig. Es lag an der Vorbereitung (fehlender Kalender), nicht am Denken. Nach den Korrekturen: 10 richtig, 2 halb.

### 2a. Sonderfälle begrenzen (Entscheidung offen, 22.12.2026)

**Befund:** Nach jedem Katalog kam Code dazu. Rechnen und Nachschlagen gehört in den Code; Flickstellen zwischen zwei
Werkzeugen (`_wetter_ergaenzen`) sind Sonderfälle.

**Vorschlag:** Neuer Code nur, wenn (a) etwas ausgerechnet wird oder (b) derselbe Fehler im Alltag zweimal vorkommt.

**Versuch:** `[werkzeugstufe] denken = "low"` gegen „aus“ messen, dazu eine allgemeine Prüfrunde („Reicht das Material für
die Frage, oder fehlt etwas?“). Hilft das, kann `_wetter_ergaenzen` wieder weg.

### 2b. Überblick über Sonderregeln (gebaut 22.12.2026)

`regeln.toml` führt jede Sonderregel mit Grund, Beleg und Schalter, `kassandra regeln` zeigt sie samt Häufigkeit, und
`tests/test_regeln.py` lehnt nicht eingetragene Regeln, überlange Prompts und Messgeschichte in Kommentaren ab.

**Offen:** Regeln ohne Beleg nacheinander mit `--ohne-regel` prüfen und streichen, was nicht fehlt. Die Analyse ist
gemessen (170 von 177 gleich, Rest überwiegend besser); Werkzeugwahl und Antwortregeln noch nicht.

**Sampling:** Herstellerwerte gegen 0.3 messen, siehe `bienenelfe.md`.

## 3. Ton der Antworten (aus dem ersten echten Mailgespräch, 20./21.12.2026)

- **Name:** Fast jede Antwort beginnt mit dem Namen des Nutzers. Einmal zur Begrüßung passt, ständig wirkt es aufgesetzt.
- **Zustimmung:** „Genau so ist es“, „Ja, das ist im Kern richtig“ – das Modell will gefallen. Bei der Idee
  „LoRA + ZIM-Datenbank“ fehlte der Hinweis, dass es dafür ein Werkzeug zum Nachschlagen braucht; „LoRA fügt
  gar kein Wissen hinzu“ war zu absolut.

**Lösungsidee:** Ein, zwei Sätze in `prompts/persona.md` (Namen sparsam; zustimmen nur, wo es stimmt, und
Einschränkungen nennen). Erst ändern, wenn sich das Muster in weiteren Gesprächen bestätigt, dann vorher/nachher
mit denselben Fragen vergleichen.

## 4. Befehle, die es noch nicht gibt

`/kiwix!` und `/dict!` gibt es seit dem 21.12.2026 (`pipeline/nachschlagen.py`, `pipeline/woerterbuch.py`), beide
auch ohne Befehl als Hintergrund. `/wiki!` (online) und `/etf!` werden noch still als normaler Text behandelt; bis
dahin sollte Kassandra sagen, dass es sie noch nicht gibt (`befehle.py`).

## 5. Nachschlagen: beobachten (aus den Katalogen vom 21.12.2026)

- **Kilimandscharo → Mount Meru:** Begriffsklärung wird jetzt nur noch am Wortlaut erkannt, die Zusammenfassung
  überspringt kurze Zeilen. Vermutete Ursache, im nächsten Lauf von `hintergrund.md` (H102) bestätigen.
- **Unsinniger Hintergrund knapp über der Schwelle:** „Wie viele Tage hat der Februar 2027?“ → „Fußball-
  Asienmeisterschaft 2027“ (Antwort trotzdem richtig). Erst an `hintergrund_min_bewertung` drehen, wenn es sich häuft.
- **Zwei Gegenstände, wo einer reicht:** „Wie jagen Raubtiere ihre Beute?“ → Raubtier und Beute (Beutetier kam
  dazu), trotz genau dieses Beispiels im Prompt. Kostet nur Zeit.
- **Erfundenes außerhalb des Auszugs:** zu einer Kleinstadt ein Autowerk „seit den 1960er Jahren“ – der Hintergrund schützt
  nur, was er enthält. Gehört zur Bewertung der Antworten (Prüfstand), nicht zum Nachschlagen.
- **NPU-Hänger:** dreimal vor dem Umbau, Ursache unbekannt. Seit `vektorsuche` beendet sich der hängende Dienst
  selbst und schreibt Gerät, Eingabe und Stack ins Journal (`journalctl -u ov-embedding | grep HAENGT`).
- **iGPU-Hänger (22.12.2026, 23:19):** Der Reranker hing 20 s an einer winzigen Eingabe (1 × 40 Tokens), der Wächter
  startete ihn neu, nach 27 s war er wieder da; Kassandra antwortete solange ohne Hintergrund. Es liegt also nicht an der
  Größe der Eingabe und nicht allein an der NPU. Gemeinsam haben beide OpenVINO, Intel-Treiber und Kernel. Der alte Dienst
  rechnete beides in einem Prozess, die drei früheren Hänger können auch von der iGPU gekommen sein. Der
  Kernel meldet zur selben Zeit „Fence expiration time out i915 … ov-reranker“: Der Auftrag an die iGPU wurde nie fertig,
  die Ursache liegt also unterhalb von Python, bei Treiber, Firmware oder Compute-Runtime. Seit dem Umbau einmal.
  Häuft es sich: Kernel, linux-firmware und intel-compute-runtime aktualisieren und bei Intel nach der Meldung suchen.

## 6. Keine Gesamtgrenze für den Kontext der Antwortstufe

**Befund (22.12.2026):** Ein zu langes Kalenderergebnis (26.573 Tokens) sprengte die 8192 Tokens; llama.cpp lehnt
dann ab und die Antwort bleibt leer (per Mail: Entschuldigung). Der Kalender hat jetzt eine eigene Obergrenze, aber
niemand prüft die Summe: Verlauf, Erinnerungen, zwei Artikel, Wörterbuch und Werkzeuge zusammen.

**Teilweise behoben (23.12.2026):** Der Mailtext selbst ist auf 10.000 Zeichen begrenzt, mit Hinweis in der Signatur.

**Lösungsidee:** Erst messen, wie nah echte Mails herankommen (`tokens_prompt` der Antwortstufe in den Mitschnitten,
dazu `max_tokens` 2048 für die Antwort). Wenn nötig, kürzt `kontext.py` nach Rang: zuerst Hintergrund und
Erinnerungen, Werkzeugergebnisse zuletzt.

## 7. Lange Gespräche: Mitte des Fadens fehlt

Ab dem vierten Turn sieht Kassandra ältere Turns nur als Kurzfassung (1500 Zeichen: der erste Turn und die jüngsten). Was
dazwischen liegt, fehlt ganz, denn die Langzeitsuche lässt das laufende Gespräch aus. **Lösungsidee:** aus dem Fenster gefallene Turns
des eigenen Fadens mitsuchen. Außerdem bleibt der erste Turn immer stehen, auch wenn sein Anliegen längst erledigt ist. Erst in
einem langen Gespräch beobachten.

## 8. Kleinere Punkte

- **Zwei Wege beim Nachschlagen:** `rangfolge.py` enthält den alten Weg (Auswahl nach Einleitung, Embedding, ColBERT) und das Hineinlesen.
  Bewährt sich das Hineinlesen bis Mitte Januar 2027, fliegt der alte Weg samt seinen Config-Werten heraus (Grundsätze 1 und 7).
- **Figur wird mit anderem Werk verwechselt:** „Ex Machina, und Ava im Vergleich zu Data und Lore?“ (25.12.2026, ohne Befehl). „Ava“ wurde ein
  eigener Gegenstand, fand „Ava (Film)“ mit nur 0,053 (Schwelle 0,02), und die Antwort beschrieb diesen fremden Film. Für Data nannte die
  Analyse einen Titel, den es nicht gibt. Beim zweiten Mal prüfen: höhere Schwelle je Gegenstand; Figuren nicht ohne ihr Werk suchen.
- **Noch ohne Messung:** Vergleiche mit drei Gegenständen und die geschätzte Schwelle 0,5 für weitere Artikel. Braucht ein paar Katalogfragen.

- **Letztes Ergebnis passt nicht:** In der Kurzfassung stand hinter einer Antwort zum Sonnenuntergang die Entfernung zur Sonne in
  Kilometern. `letzter_wert()` nimmt bei `astro` die falsche Zahl.

- **Entfernung auf Reisen:** „Ich fahre morgen nach München“ bekam 612 km Luftlinie ohne den Hinweis, dass der Fahrweg länger ist, obwohl
  das im Material steht. Kommt es wieder vor: „Sag das dem Nutzer“ im Werkzeugtext, das hat beim Zeitkonto geholfen.
- **Wetterwerte aufgezählt:** Auf die Frage nach dem Regenschirm folgten auch Wind und Millimeter. Beobachten.

- **Wohnort und Astro:** Ein gemerkter Wohnort gilt fürs Wetter und `city_distance`, Sonnen- und Mondzeiten
  rechnen weiter mit `[werkzeuge] breite/laenge`. Lösung: die Koordinaten des Wohnorts über die Ortssuche holen.
- **ETF:** IE00B4L5Y983 wurde zu IWDA.L (London, USD) aufgelöst, nicht zur Xetra-Notierung in Euro. Prüfen,
  welche Börse gewünscht ist, und die Suche in `etf.py` danach ausrichten.
- **Analyse „Hast du Hobbys?“** → typ `bewertung` statt `frage`. Bisher ohne Folgen für die Antwort; beobachten.
- **Zusammengeschriebene Titel:** „ExMachina“ fand den Artikel „Ex Machina (Film)“ nicht, die Antwort kam ohne Nachschlagen aus dem Modell.
  Kommt es im Alltag wieder vor: der Analyse sagen, dass sie Namen in üblicher Schreibweise nennt.
- **Irrtum in der Frage:** Gefragt war nach dem Mitarbeiter, der einen Chatbot für bewusst hielt, der Nutzer nannte dabei die falsche Firma.
  Kassandra fand eine andere Person dieser Firma und bestätigte sie („Ja, das mit …“). Besser wäre: sagen, was gefunden wurde, und
  nachfragen, ob das gemeint ist. Beobachten.
