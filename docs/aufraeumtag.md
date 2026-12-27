# Der Aufräumtag

Nach jeder größeren Neuerung, bevor die nächste kommt. **An diesem Tag entsteht nichts Neues.** Ansehen, messen, wegnehmen, dann erst entscheiden.
„Alles bleibt, wie es ist“ ist ein gutes Ergebnis.

| | Frage | Womit |
| --- | --- | --- |
| 1 | Läuft alles? | `kassandra pruefen`, dann die Tests |
| 2 | Was ging im Alltag schief? | die Mails der letzten Zeit, eigene Eindrücke |
| 3 | Welche Punkte sind noch offen? | `offene-punkte.md`: Erledigtes raus, nach Dringlichkeit sortieren |
| 4 | Gibt es toten Code? | `uvx vulture kassandra`, `uvx ruff check --select F kassandra tests` |
| 5 | Welche Sonderregeln greifen nie? | `kassandra regeln` |
| 6 | Ist im Kontext noch Platz? | `python3 pruefstand/kontext_messen.py` |
| 7 | Stimmen README und `docs/` noch? | einmal lesen |
| 8 | Sind Pakete veraltet? Zwei-, dreimal im Jahr genügt. | `uv pip list --outdated` |

**Dabei gilt:**

- Bevor etwas verschwindet, fragen, wofür es einmal gedacht war. Und messen, ob es fehlt.
- Bei Vergleichen erst den heutigen Stand gegen sich selbst laufen lassen (`bienenelfe.md`). Nur was darüber hinausgeht, ist ein Unterschied.
- `vulture` meldet auch Lebendiges: Werkzeuge werden über ihren Namen gefunden, nicht aufgerufen. Jede Meldung ansehen.
- Am Ende alles einchecken, damit das Neue auf einem sauberen Stand beginnt.
