"""Themen: Turns, die im Graphen eng zusammenhängen, bilden ein Thema mit einer Zusammenfassung vom Modell.

Wie die „Reflexion“ bei Generative Agents (Park u. a., 2023): aus mehreren Erinnerungen wird eine übergeordnete. So
findet „Gartenprojekt“ Gespräche, in denen das Wort nie vorkam.

Zuordnen (ohne Modell): ein Turn kommt zum Thema seines stärksten Nachbarn, wenn die Kante ab [memory]
themen_schwelle liegt, sonst beginnt er ein eigenes. Themen verschmelzen nicht nachträglich.
Zusammenfassen (Modell): sobald ein Thema mindestens zwei Turns hat und ein neuer dazukam, wird die Zusammenfassung
aus den Turns neu gebaut (nie fortgeschrieben) und als Vektor gespeichert, damit die Langzeitsuche sie findet.
"""

from __future__ import annotations

import time
from datetime import datetime

import numpy as np

from .. import prompts
from ..config import Config
from ..modell.verbindung import DienstFehler
from ..zustand import Schritt, Zustand
from .datenbank import Datenbank
from .kurzfassung import kern

SCHEMA = {"type": "object", "properties": {"titel": {"type": "string"}, "zusammenfassung": {"type": "string"}},
          "required": ["titel", "zusammenfassung"], "additionalProperties": False}
MAX_WOERTER = 80


def zuordnen(db: Datenbank, schwelle: float) -> list[int]:
    """Turns mit Kanten-Berechnung, aber ohne Thema, einem Thema zuordnen. Rückgabe: geänderte Themen."""
    offen = [i for (i,) in db.sql.execute(
        "SELECT f.turn_id FROM kanten_fertig f LEFT JOIN thema_turns m ON m.turn_id = f.turn_id "
        "WHERE m.turn_id IS NULL ORDER BY f.turn_id").fetchall()]
    geaendert: set[int] = set()
    for t in offen:
        nachbar = db.sql.execute(
            "SELECT m.thema_id, k.gewicht FROM kanten k JOIN thema_turns m ON m.turn_id = CASE WHEN k.a = ? "
            "THEN k.b ELSE k.a END WHERE (k.a = ? OR k.b = ?) AND k.gewicht >= ? ORDER BY k.gewicht DESC LIMIT 1",
            (t, t, t, schwelle)).fetchone()
        if nachbar:
            thema = nachbar[0]
        else:
            thema = db.sql.execute("INSERT INTO themen (veraltet) VALUES (0)").lastrowid
        db.sql.execute("INSERT INTO thema_turns (turn_id, thema_id) VALUES (?, ?)", (t, thema))
        db.sql.execute("UPDATE themen SET veraltet = 1 WHERE id = ?", (thema,))
        geaendert.add(thema)
    db.sql.commit()
    return sorted(geaendert)


def _turns(db: Datenbank, thema: int, anzahl: int) -> list[tuple]:
    return db.sql.execute(
        "SELECT t.zeit, t.frage, t.antwort FROM thema_turns m JOIN turns t ON t.id = m.turn_id WHERE m.thema_id = ? "
        "ORDER BY t.zeit DESC LIMIT ?", (thema, anzahl)).fetchall()[::-1]


async def zusammenfassen(db: Datenbank, modell, embedding, config: Config, thema: int, z: Zustand | None = None) -> bool:
    """Neue Zusammenfassung für ein Thema mit mindestens zwei Turns. Rückgabe: ob es eine gibt. Wirft DienstFehler."""
    turns = _turns(db, thema, config.memory.themen_max_turns)
    if len(turns) < 2:
        db.sql.execute("UPDATE themen SET veraltet = 0 WHERE id = ?", (thema,))
        db.sql.commit()
        return False
    zeilen = [f"- {datetime.fromisoformat(z):%d.%m.%Y}: Nutzer: {' '.join(f.split())} → Kassandra: {kern(a)}"
              for z, f, a in turns]
    a = await modell.chat([{"role": "system", "content": prompts.lade("thema", max_woerter=MAX_WOERTER)},
                           {"role": "user", "content": "Gespräche zum Thema:\n" + "\n".join(zeilen)}],
                          json_schema=SCHEMA, schema_name="thema", denken=None, temperatur=0.0,
                          max_tokens=400, zeitlimit=config.analyse.zeitlimit)
    try:
        d = a.json()
        titel, text = " ".join(str(d["titel"]).split()), " ".join(str(d["zusammenfassung"]).split())
    except (ValueError, KeyError, TypeError):
        raise DienstFehler("Sprachmodell", f"Themen-Zusammenfassung unbrauchbar: {a.text[:120]!r}") from None
    vektor = (await embedding.dicht([f"{titel}: {text}"]))[0]
    db.sql.execute("UPDATE themen SET titel = ?, zusammenfassung = ?, turns = ?, aktualisiert = ?, modell = ?, "
                   "vektor = ?, veraltet = 0 WHERE id = ?",
                   (titel, text, len(turns), turns[-1][0], config.embedding.modell,
                    np.asarray(vektor, dtype=np.float32).tobytes(), thema))
    db.sql.commit()
    if z is not None:
        z.themen_neu.append({"titel": titel, "turns": [f for _, f, _ in turns], "zusammenfassung": text})
    return True


async def aktualisieren(z: Zustand, db: Datenbank, modell, embedding, config: Config) -> None:
    """Nach dem Speichern: zuordnen und veraltete Themen neu zusammenfassen (ein Schritt „themen“)."""
    mc = config.memory
    if not (mc.aktiv and mc.langzeit and mc.themen) or modell is None or embedding is None:
        return
    zuordnen(db, mc.themen_schwelle)
    veraltet = [i for (i,) in db.sql.execute("SELECT id FROM themen WHERE veraltet = 1").fetchall()]
    if not veraltet:
        return
    schritt = Schritt("themen")
    z.schritte.append(schritt)
    beginn = time.monotonic()
    try:
        for thema in veraltet:
            await zusammenfassen(db, modell, embedding, config, thema, z)
    except DienstFehler as e:
        schritt.fehler = f"{e.meldung} – das Thema wird beim nächsten Mal zusammengefasst"
    schritt.dauer_ms = (time.monotonic() - beginn) * 1000


def kandidaten(db: Datenbank, gespraech: str, modell: str) -> list[tuple]:
    """Themen mit Zusammenfassung, die mindestens einen Turn aus einem ANDEREN Gespräch haben:
    (thema_id, titel, zusammenfassung, turns, aktualisiert, vektor)."""
    return db.sql.execute(
        "SELECT h.id, h.titel, h.zusammenfassung, h.turns, h.aktualisiert, h.vektor FROM themen h "
        "WHERE h.vektor IS NOT NULL AND h.modell = ? AND EXISTS (SELECT 1 FROM thema_turns m JOIN turns t "
        "ON t.id = m.turn_id WHERE m.thema_id = h.id AND t.gespraech != ?)", (modell, gespraech)).fetchall()
