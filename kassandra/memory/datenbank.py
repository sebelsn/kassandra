"""Die Gedächtnis-Datenbank: eine SQLite-Datei im Datenordner, ohne eigenen Dienst.

Tabellen: turns – ein Turn (Frage + Antwort + was die Analyse erkannt hat) je Zeile;
fakten – was der Nutzer über sich gesagt hat (memory/fakten.py);
vektoren – Embedding je Turn für die Langzeitsuche (memory/langzeit.py);
kanten – Graph zwischen ähnlichen Turns (memory/graph.py); stichworte – Volltextsuche (memory/stichworte.py).
In turns zählen abrufe und zuletzt, wie oft und wann ein Turn als Erinnerung gebraucht wurde (memory/staerke.py).
Spätere Etappen fügen Tabellen hinzu; die Version steht in PRAGMA user_version.
Mit pfad=":memory:" lebt die Datenbank nur im Arbeitsspeicher (für Prüfstandsläufe und Tests).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from ..zustand import Turn

VERSION = 9

_SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    gespraech    TEXT NOT NULL,
    zeit         TEXT NOT NULL,
    frage        TEXT NOT NULL,
    antwort      TEXT NOT NULL,
    thema        TEXT NOT NULL DEFAULT '',
    typ          TEXT NOT NULL DEFAULT '',
    begriffe     TEXT NOT NULL DEFAULT '[]',
    tools        TEXT NOT NULL DEFAULT '[]',
    letzter_wert TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS turns_gespraech ON turns (gespraech, zeit);
DROP TABLE IF EXISTS gespraeche;   -- Kurzfassung vom Modell, wird nicht mehr benutzt
CREATE TABLE IF NOT EXISTS fakten (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    text         TEXT NOT NULL,
    quelle       TEXT NOT NULL DEFAULT 'befehl',   -- befehl (/merke!) | auto
    gespraech    TEXT NOT NULL DEFAULT '',
    erstellt     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vektoren (                -- Langzeitsuche (memory/langzeit.py)
    turn_id      INTEGER NOT NULL,
    art          TEXT NOT NULL,                     -- frage (nur die Frage) | turn (Frage + Antwort)
    modell       TEXT NOT NULL,
    vektor       BLOB NOT NULL,                     -- float32
    PRIMARY KEY (turn_id, art)
);
CREATE TABLE IF NOT EXISTS kanten (                  -- Graph (memory/graph.py): ähnliche Turns, a < b
    a            INTEGER NOT NULL,
    b            INTEGER NOT NULL,
    gewicht      REAL NOT NULL,
    PRIMARY KEY (a, b)
);
CREATE TABLE IF NOT EXISTS kanten_fertig (turn_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS themen (                  -- Themen (memory/themen.py): eng zusammenhängende Turns
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    titel           TEXT NOT NULL DEFAULT '',
    zusammenfassung TEXT NOT NULL DEFAULT '',       -- vom Modell, jedes Mal neu aus den Turns
    turns           INTEGER NOT NULL DEFAULT 0,      -- so viele Turns flossen in die Zusammenfassung
    aktualisiert    TEXT,                            -- Zeit des jüngsten Turns darin
    modell          TEXT,
    vektor          BLOB,
    veraltet        INTEGER NOT NULL DEFAULT 1       -- 1 = neuer Turn dazu, Zusammenfassung fehlt
);
CREATE TABLE IF NOT EXISTS thema_turns (turn_id INTEGER PRIMARY KEY, thema_id INTEGER NOT NULL);
"""


class Datenbank:
    def __init__(self, pfad: str | Path):
        if str(pfad) != ":memory:":
            Path(pfad).parent.mkdir(parents=True, exist_ok=True)
        self.pfad = pfad
        self._db = sqlite3.connect(str(pfad))
        self._db.execute("PRAGMA secure_delete = ON")  # Gelöschtes in der Datei überschreiben, nicht nur freigeben
        spalten = [z[1] for z in self._db.execute("PRAGMA table_info(vektoren)").fetchall()]
        if spalten and "art" not in spalten:          # Version 4: ein Vektor je Turn → neu aufbauen (nachholen)
            self._db.execute("DROP TABLE vektoren")
        self._db.executescript(_SCHEMA)
        spalten = [z[1] for z in self._db.execute("PRAGMA table_info(turns)").fetchall()]
        if "abrufe" not in spalten:                   # Version 7: Stärke einer Erinnerung (memory/staerke.py)
            self._db.execute("ALTER TABLE turns ADD COLUMN abrufe INTEGER NOT NULL DEFAULT 0")
            self._db.execute("ALTER TABLE turns ADD COLUMN zuletzt TEXT")
        spalten = [z[1] for z in self._db.execute("PRAGMA table_info(fakten)").fetchall()]
        if "aktiv" in spalten:                        # Version 8: Vergessenes war nur abgeschaltet
            self._db.execute("DELETE FROM fakten WHERE aktiv = 0")
            self._db.execute("ALTER TABLE fakten DROP COLUMN aktiv")
            self._db.execute("ALTER TABLE fakten DROP COLUMN vergessen")
        try:                                          # Stichwortsuche (memory/stichworte.py), falls SQLite FTS5 kann
            self._db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS stichworte USING fts5(frage, antwort, "
                             "tokenize = 'unicode61 remove_diacritics 2')")
            self.fts = True
        except sqlite3.OperationalError:
            self.fts = False
        if self._db.execute("PRAGMA user_version").fetchone()[0] < VERSION:
            self._db.execute(f"PRAGMA user_version = {VERSION}")
        self._db.commit()

    @property
    def sql(self) -> sqlite3.Connection:
        return self._db

    def close(self):
        self._db.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def turn_speichern(self, gespraech: str, t: Turn) -> int:
        cur = self._db.execute(
            "INSERT INTO turns (gespraech, zeit, frage, antwort, thema, typ, begriffe, tools, letzter_wert) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (gespraech, t.zeit.isoformat(timespec="seconds"), t.frage, t.antwort, t.thema, t.typ,
             json.dumps(t.begriffe, ensure_ascii=False), json.dumps(t.tools, ensure_ascii=False), t.letzter_wert))
        self._db.commit()
        return cur.lastrowid

    def letzte_turns(self, gespraech: str, vor: datetime, anzahl: int, max_minuten: float) -> list[Turn]:
        """Die letzten Turns des Gesprächs vor dem Zeitpunkt `vor`, höchstens `max_minuten` alt; älteste zuerst."""
        grenze = vor - timedelta(minutes=max_minuten)
        zeilen = self._db.execute(
            "SELECT zeit, frage, antwort, thema, typ, begriffe, tools, letzter_wert FROM turns "
            "WHERE gespraech = ? AND zeit <= ? AND zeit >= ? ORDER BY zeit DESC, id DESC LIMIT ?",
            (gespraech, vor.isoformat(timespec="seconds"), grenze.isoformat(timespec="seconds"), anzahl)).fetchall()
        return [Turn(zeit=datetime.fromisoformat(z), frage=f, antwort=a, thema=th, typ=ty,
                     begriffe=json.loads(b), tools=json.loads(tl), letzter_wert=w)
                for z, f, a, th, ty, b, tl, w in reversed(zeilen)]

    def anzahl(self, gespraech: str | None = None, vor: datetime | None = None) -> int:
        if gespraech is None:
            return self._db.execute("SELECT COUNT(*) FROM turns").fetchone()[0]
        if vor is None:
            return self._db.execute("SELECT COUNT(*) FROM turns WHERE gespraech = ?", (gespraech,)).fetchone()[0]
        return self._db.execute("SELECT COUNT(*) FROM turns WHERE gespraech = ? AND zeit <= ?",
                                (gespraech, vor.isoformat(timespec="seconds"))).fetchone()[0]

    def vergessen(self, gespraech: str) -> int:
        ids = "(SELECT id FROM turns WHERE gespraech = ?)"
        self._db.execute(f"DELETE FROM vektoren WHERE turn_id IN {ids}", (gespraech,))
        self._db.execute(f"DELETE FROM kanten WHERE a IN {ids} OR b IN {ids}", (gespraech, gespraech))
        self._db.execute(f"DELETE FROM kanten_fertig WHERE turn_id IN {ids}", (gespraech,))
        if self.fts:
            self._db.execute(f"DELETE FROM stichworte WHERE rowid IN {ids}", (gespraech,))
        # Die Zusammenfassung enthält auch die gelöschten Turns: weg damit, aus dem Rest entsteht eine neue.
        self._db.execute(f"UPDATE themen SET veraltet = 1, titel = '', zusammenfassung = '', vektor = NULL "
                         f"WHERE id IN (SELECT thema_id FROM thema_turns "
                         f"WHERE turn_id IN {ids})", (gespraech,))
        self._db.execute(f"DELETE FROM thema_turns WHERE turn_id IN {ids}", (gespraech,))
        n = self._db.execute("DELETE FROM turns WHERE gespraech = ?", (gespraech,)).rowcount
        self._db.commit()
        return n
