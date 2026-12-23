"""Stärke einer Erinnerung nach der Vergessenskurve (Ebbinghaus), wie bei MemoryBank (Zhong u. a., 2023).

  Behalten R = exp(−t / S)    t = Tage seit dem letzten Abruf (oder seit dem Gespräch)
                              S = [memory] langzeit_halten_tage × (1 + Anzahl der Abrufe)
Jeder Abruf als Erinnerung stärkt den Turn und setzt die Zeit zurück: Was gebraucht wird, bleibt; was nie wieder
gefragt wird, verblasst.
Unter [memory] langzeit_vergessen gilt ein Turn als vergessen: er wird nicht mehr gesucht, bleibt aber gespeichert
(die Kurzfassung des eigenen Gesprächs braucht ihn weiter).
Für die Reihenfolge der Kandidaten zählt R mit dem Gewicht langzeit_gewicht_aktualitaet.
"""

from __future__ import annotations

import math
from datetime import datetime

from .datenbank import Datenbank


def behalten(zeit: datetime, zuletzt: datetime | None, abrufe: int, jetzt: datetime, halten_tage: float) -> float:
    tage = max((jetzt - (zuletzt or zeit)).total_seconds() / 86400, 0.0)
    return math.exp(-tage / (halten_tage * (1 + max(abrufe, 0))))


def abgerufen(db: Datenbank, turn_ids: list[int], jetzt: datetime) -> None:
    if not turn_ids:
        return
    db.sql.executemany("UPDATE turns SET abrufe = abrufe + 1, zuletzt = ? WHERE id = ?",
                       [(jetzt.isoformat(timespec="seconds"), i) for i in turn_ids])
    db.sql.commit()
