"""Graph der Langzeitsuche: Kanten zwischen ähnlichen Turns (auch über Gespräche hinweg).

Eine Kante verbindet zwei Turns, deren Vektoren aus Frage + Antwort ab [memory] langzeit_kante ähnlich sind
(je Turn höchstens KANTEN_JE_TURN, die stärksten). Bei der Suche kommen die Nachbarn der Treffer dazu – so wird
auch ein Turn gefunden, der nur über einen anderen mit der Frage zusammenhängt
(„Lärchenholz schützen“ über das Hochbeet).
"""

from __future__ import annotations

import numpy as np

from .datenbank import Datenbank

KANTEN_JE_TURN = 5
JE_MAL = 50


def _vektoren(db: Datenbank, modell: str) -> tuple[list[int], np.ndarray]:
    zeilen = db.sql.execute("SELECT turn_id, vektor FROM vektoren WHERE art = 'turn' AND modell = ? ORDER BY turn_id",
                            (modell,)).fetchall()
    if not zeilen:
        return [], np.zeros((0, 0), dtype=np.float32)
    matrix = np.vstack([np.frombuffer(v, dtype=np.float32) for _, v in zeilen])
    norm = np.linalg.norm(matrix, axis=1, keepdims=True)
    return [i for i, _ in zeilen], matrix / np.where(norm == 0, 1.0, norm)


def nachholen(db: Datenbank, modell: str, schwelle: float) -> int:
    """Kanten für Turns mit Vektor, die noch keine berechnet haben. Rückgabe: Anzahl bearbeiteter Turns."""
    offen = [i for (i,) in db.sql.execute(
        "SELECT v.turn_id FROM vektoren v LEFT JOIN kanten_fertig f ON f.turn_id = v.turn_id "
        "WHERE v.art = 'turn' AND v.modell = ? AND f.turn_id IS NULL LIMIT ?", (modell, JE_MAL)).fetchall()]
    if not offen:
        return 0
    ids, matrix = _vektoren(db, modell)
    stelle = {t: n for n, t in enumerate(ids)}
    for t in offen:
        aehnlich = matrix @ matrix[stelle[t]]
        aehnlich[stelle[t]] = -1.0
        for n in np.argsort(-aehnlich)[:KANTEN_JE_TURN]:
            if aehnlich[n] < schwelle:
                break
            a, b = sorted((t, ids[n]))
            db.sql.execute("INSERT OR REPLACE INTO kanten (a, b, gewicht) VALUES (?, ?, ?)", (a, b, float(aehnlich[n])))
        db.sql.execute("INSERT OR IGNORE INTO kanten_fertig (turn_id) VALUES (?)", (t,))
    db.sql.commit()
    return len(offen)


def nachbarn(db: Datenbank, turn_ids: list[int], min_gewicht: float) -> list[tuple[int, float, int]]:
    """(Nachbar, Gewicht, über welchen Turn) für die gegebenen Turns, stärkste zuerst; ohne die Turns selbst."""
    if not turn_ids:
        return []
    platz = ",".join("?" * len(turn_ids))
    zeilen = db.sql.execute(
        f"SELECT b, gewicht, a FROM kanten WHERE a IN ({platz}) AND gewicht >= ? "
        f"UNION ALL SELECT a, gewicht, b FROM kanten WHERE b IN ({platz}) AND gewicht >= ?",
        (*turn_ids, min_gewicht, *turn_ids, min_gewicht)).fetchall()
    gesehen, raus = set(turn_ids), []
    for n, g, ueber in sorted(zeilen, key=lambda z: -z[1]):
        if n not in gesehen:
            gesehen.add(n)
            raus.append((n, g, ueber))
    return raus
