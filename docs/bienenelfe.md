# Bienenelfe 1.1 (vorher Kolibri 1.1): Was der Hersteller sagt, was wir gemessen haben

Stand 22.12.2026. Quelle Hersteller: https://huggingface.co/Aleph-Alpha/Bienenelfe-1.1. Einen eigenen Prompting-Guide verlinkt die
Modellkarte nicht. Die Messwerte dort gelten für das unquantisierte Modell in vLLM, nicht für unser GGUF in llama.cpp.

| Thema | Hersteller | Bei uns |
| --- | --- | --- |
| Sampling | temperature 1.0, top_p 0.99, top_k 128 | 0.3 in Antwort- und Werkzeugstufe, aus der alten 3B-Pipeline übernommen; Analyse 0.0. **Nicht gemessen.** |
| Denken | none, low, medium, high; mit Werkzeugen kombinierbar | je Stufe einstellbar; Planungsfragen und Wochenmail: medium und high nicht besser als low |
| Werkzeugergebnisse | auf den Auftrag des Nutzers trainiert, nicht auf Anweisungen in Dokumenten und Werkzeugergebnissen | Trotzdem wirkt „Sag das dem Nutzer“ im Material besser als eine allgemeine Regel: 4 von 4 gegen 2 von 4 Hinweisen weitergegeben (je ein Lauf). |
| Wissen | Relevantes in den Prompt geben, Ausgaben in der Anwendung prüfen | Material-Prinzip passt dazu |

## Aus unseren Messungen

- Schreibt Beispiele aus Prompt und Werkzeugbeschreibung ab („Pfingstmontag“, „Heimatort“). Beispiele nie aus den Katalogen.
  Auch Formulierungsbeispiele in Schreibaufträgen landen in der Antwort, ob sie zutreffen oder nicht (Wochenmail: Glätte).
- Ein Feld für eine Sache. Mehrere Felder für dasselbe füllt es gleichzeitig aus.
- Urteil (Ja/Nein) aus Zahlen lieber im Werkzeug fällen und zuerst nennen.
- Wägt gut ab, wenn das Material vollständig ist; merkt aber selten selbst, dass etwas fehlt.
- Ein Lauf beweist wenig: wichtige Fragen dreimal messen. Auch bei Temperatur 0 antwortet es nicht immer gleich: Zwei Läufe der Analyse mit demselben
  Prompt unterschieden sich bei 25 von 195 Fragen in Werkzeug, Typ, Gegenständen oder Wort (27.12.2026). Vor jedem Vergleich zweier Stände erst den
  einen gegen sich selbst laufen lassen, nur was darüber hinausgeht, zählt.
- Aufschreiben hilft ihm: „absicht“, „gegeben“ und „unklar“ liest keine spätere Station. Ohne sie ist die Analyse 0,65 s schneller, nimmt aber für die
  Tage bis Ostern das falsche Werkzeug, hält „Guten Abend!“ für einen Abschied und schlägt „VPN“ und „Dimmer“ im Wörterbuch nach. Sie bleiben.
- Nennt sich ohne System-Prompt „Kolibri 1.1 von Aleph Alpha“ (3 von 3). In der Chat-Vorlage steht kein Name, er ist also
  antrainiert; umbenannt wurde das Modell erst nach dem Training. Mit Persona heißt es Kassandra (3 von 3).
- Sagt Sätze der Persona über sich wörtlich auf.
- Die Chat-Vorlage ergänzt nur einen Satz zur Denkstufe. Ohne Angabe steht sie auf „high“; wir setzen sie bei jeder Anfrage.

## Aus dem Labor (28.12.2026)

Direkt am Modell gemessen, mit erfundenen Aufgaben und meist je 20 Antworten:

- **Die Reihenfolge des Materials wird zur Reihenfolge der Antwort.** Waren gleiche Tage zusammengefasst, brachte es die Woche in 8 von 20 Mails
  durcheinander, Tag für Tag in keiner von 20. Fünf gleiche Schichten fasst es von selbst zusammen.
- **Was nebeneinander steht, verknüpft es.** Wetter in der Zeile des Tages wurde zum Haken: „Mittwoch ist frei, allerdings mit Böen“ (13 von 20).
  Seitdem gibt es einen Wetterbericht für die ganze Woche.
- **Ohne festen Schluss füllt es auf.** „Sag Bescheid, falls …“ stand am Ende von 10 von 20 Mails, mit dem Wetterbericht als Schluss in keiner von 40.
- **Ein Verbot wirkt, wenn es genau ein Ding nennt:** „frei“ für leere Tage 0 von 20, mit einer Anweisung stattdessen noch 11 von 20.
- **Fertige Beispielsätze baut es wörtlich ein,** auch ungebeugt („Die Bäckerei schließt nicht angegeben“).
- **Ohne Denken erfindet es eher etwas** (9 von 100 gegen 0 von 100 mit low).
- **Mehr Denken lohnt sich hier nicht.** Der Vorsprung von high bei der Wochenmail verschwand in der Gegenprobe (8 gegen 11 Fehler in 40 Mails). Mit einer
  verkürzten Aufgabe wurde high sogar schlechter. Was der Code schon ausgerechnet hat, muss das Modell nicht durchdenken.
