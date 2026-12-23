# Vision in der alten Kassandra – Beschreibung und Plan

Stand: 20.12.2026 · Code: `kassandra_alt` (`kassandra_infra_vision.py`, `kassandra_infra_vision_backend.py`, `vision_shared.py`, `css_named_colors*.py`)

Vision ist im Neubau zunächst nicht enthalten. Die Pipeline bekommt aber einen freien Platz dafür: ein Werkzeug, das aus einem Bildanhang einen Textblock macht. Bis er gefüllt ist, sagt Kassandra bei Mails mit Bild ehrlich, dass sie Bilder noch nicht lesen kann, und beantwortet den Text trotzdem. Die alte Lösung lässt sich nicht übernehmen, weil sie auf einem selbst trainierten LoRA für Granite 4.1 beruht.

## Plan

1. **Neubau ohne Vision.** Die Schnittstelle „Bild → Textblock“ ist angelegt, aber leer.
2. **OCR als erste Füllung.** Eine klassische Texterkennung auf der CPU, ohne Training und ohne Grafikspeicher. Ergebnis: ein Materialblock mit dem sichtbaren Text.
3. **Bildbeschreibung später, falls gewünscht.** Möglich über ein fertiges kleines Vision-Modell als eigenen Dienst oder über ein multimodales Hauptmodell. In beiden Fällen bleibt die Schnittstelle gleich.

## So funktionierte die alte Lösung

Die Bildbeschreibung war zweigeteilt, nach demselben Prinzip wie die übrige Pipeline: Was sich berechnen lässt, berechnet Python. Das Modell liefert nur die Deutung.

| Teil | Wer | Was |
| --- | --- | --- |
| Bild prüfen und aufbereiten | Python | Größenlimits (25 MB, 100 Megapixel), EXIF-Drehung, Transparenz auf Weiß, Skalierung auf das Patch-Raster |
| Dominante Farben | Python | Pillow-Quantisierung, Abgleich in CIELAB mit CSS-Farbnamen, deutsche Farbnamen, Anteil in Prozent |
| Helligkeit und Kontrast | Python | Helligkeit 0–255, Michelson-Kontrast, grobe Einordnung als Hinweis |
| Objekte zählen | YOLOE (Detektor, ohne Prompt) | Zählung je Klasse; nur Klassen mit mindestens zwei Treffern, Szenenklassen ausgefiltert; ausdrücklich als Näherungswert markiert |
| Bild-Encoder | SigLIP2 (eingefroren, auf der iGPU per OpenVINO) | Bild → Bild-Embeddings |
| Projektor | Selbst trainiert | Bild-Embeddings → Eingaberaum von Granite |
| Deutung | Granite 4.1 mit Vision-LoRA | Objektliste, Licht, Perspektive, Tiefenschärfe, Komposition, sichtbarer Text; dazu ein Ästhetik-Score |

Trainiert wurde mit 63.836 Beispielen. Ein Qwen-Modell diente als Lehrer, und die Datensätze wurden mit denselben Funktionen aus `vision_shared.py` gebaut wie die Produktion. Damit konnten Training und Betrieb nicht auseinanderlaufen. Die Anfrage lief über `/v1/completions` mit fertig zusammengesetzten Eingabe-Embeddings statt über ein Chat-Template, damit das Format exakt dem Training entsprach.

Der Prompt war bewusst schlank, weil das Format gelernt war: sachlich, auf Deutsch, keine Eigennamen von Orten, Marken oder Personen. Ausgabeformat des Modells: `OBJEKTE:` / `1)` bis `4)` / `TEXT:`.

### Der Kontextblock für die Antwortstufe

```
[Bildanalyse]
Objekte: …
Objektzählung durch einen Detektor (Näherungswert, kann irren): 3x cake, …
Farben: Dunkelblau (34 %), Weiß (21 %), …
Licht: …
Perspektive: …
Tiefenschärfe: …
Komposition: …
Kontrast: …
Sichtbarer Text: "…"
```

### Was die Pipeline rund um Bilder konnte

- Eine Folgemail ohne neues Bild bezog sich auf das gemerkte Bild der Konversation (24 Stunden).
- Bei einem frischen Bild wurde der Abruf von Erinnerungen übersprungen, damit alte Bildbeschreibungen nicht mit dem neuen Bild konkurrierten.
- Mehrere Bilder in einer Mail wurden erkannt und im Hinweis erwähnt.
- Schlug die Bildanalyse fehl, bekam die Antwortstufe einen Fehlerblock mit der Anweisung, nichts zu erfinden, und die Textfrage wurde trotzdem beantwortet.

## Was sich wiederverwenden lässt

- **`vision_shared.py` (Farben, Helligkeit, Kontrast, Bildvorbereitung)** ist modellunabhängig und kann in jede spätere Lösung.
- **`css_named_colors*.py`** für deutsche Farbnamen.
- **Die Bildprüfung** (Limits, Drehung, Transparenz) und die Fehlerbehandlung aus `kassandra_infra_vision.py`.
- **Das Format des Kontextblocks** und die Regeln „aktuelles Bild ist JETZT gemeint“ bzw. „früheres Bild nur bei Bezug“.
- **Die Bild-Logik der Pipeline** (Bild merken, Erinnerungen bei frischem Bild überspringen).

Nicht wiederverwendbar: SigLIP2-Encoder, Projektor, Vision-LoRA und Ästhetik-Score. Sie gehören fest zu Granite 4.1.
