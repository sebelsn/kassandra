"""Stichwortsuche über SQLite FTS5 (BM25), ergänzend zum Embedding – wie die hybride Suche bei Zep/Graphiti.

Das Embedding erkennt auch die Satzform wieder („Was hatte … nochmal“), die Stichwortsuche nur Wörter: seltene
Namen und Begriffe („Jens“, „Hochbeet“, „Lärchenholz“) findet sie unabhängig davon, wie die Frage gebaut ist.
Sie liefert nur Kandidaten; ob eine Erinnerung mitkommt, entscheidet weiter der Reranker.
"""

from __future__ import annotations

import re

from .datenbank import Datenbank

# Häufige Wörter ohne Inhalt (Fragewörter, Hilfsverben, Pronomen, Füllwörter)
_OHNE = set("""aber alle alles also auch auf aus bei bin bis bist da damit dann das dass dein deine dem den denn der des
dich die dies diese dieser dir doch dort du durch ein eine einem einen einer eines etwa euch fuer für gab gibt
habe haben hast hat hatte hatten hattest hier ich ihr im in ist ja jetzt kann kannst mal man mein meine meinem
meinen meiner mich mir mit muss nach nicht noch nochmal nun nur ob oder schon sehr sein seine sich sie sind so
soll sollte uber über um und uns unser unsere vom von vor war waren warum was weil welche welcher welches wenn
wer werden wie wieder wir wird wo wurde zu zum zur bitte gerne gern neulich besprochen gesprochen erklärt
erklaert empfohlen eigentlich""".split())


def nachholen(db: Datenbank, je_mal: int = 200) -> int:
    if not db.fts:
        return 0
    zeilen = db.sql.execute(
        "SELECT t.id, t.frage, t.antwort FROM turns t LEFT JOIN stichworte s ON s.rowid = t.id "
        "WHERE s.rowid IS NULL AND t.antwort != '' LIMIT ?", (je_mal,)).fetchall()
    db.sql.executemany("INSERT INTO stichworte (rowid, frage, antwort) VALUES (?, ?, ?)", zeilen)
    db.sql.commit()
    return len(zeilen)


def suchwoerter(text: str) -> list[str]:
    woerter = re.findall(r"[\wäöüÄÖÜß]{3,}", text.lower())
    return list(dict.fromkeys(w for w in woerter if w not in _OHNE and not w.isdigit()))


def suchen(db: Datenbank, text: str, gespraech: str, bis: str, anzahl: int) -> list[int]:
    """Turn-IDs anderer Gespräche, nach BM25 sortiert (beste zuerst)."""
    woerter = suchwoerter(text)
    if not db.fts or not woerter or anzahl <= 0:
        return []
    anfrage = " OR ".join(f'"{w}"' for w in woerter)
    try:
        zeilen = db.sql.execute(
            "SELECT s.rowid FROM stichworte s JOIN turns t ON t.id = s.rowid "
            "WHERE stichworte MATCH ? AND t.gespraech != ? AND t.zeit <= ? ORDER BY bm25(stichworte) LIMIT ?",
            (anfrage, gespraech, bis, anzahl)).fetchall()
    except Exception:
        return []
    return [r[0] for r in zeilen]
