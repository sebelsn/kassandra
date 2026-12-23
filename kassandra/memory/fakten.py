"""Fakten: was der Nutzer über sich gesagt hat (Wohnort, Schichtdienst, Haustiere …). Gilt über Gespräche hinweg.

Gespeichert wird per Befehl (/merke!, befehle.py) oder automatisch (fakten_auto.py, [fakten] auto = an).
Im Kontext: bis [fakten] alle_bis alle, darüber die passendsten nach dem Reranker.
Ein Wohnort („Ich wohne in Hamburg.“) gilt als Standardort fürs Wetter und geht dem Heimatort aus der Config vor;
/vergiss! nimmt ihn zurück, weil der Ort nur im Fakt selbst steht.
"""

from __future__ import annotations

import re
from datetime import datetime

from ..config import Config
from ..modell.verbindung import DienstFehler
from ..zustand import Schritt, Zustand
from .datenbank import Datenbank

MAX_ZEICHEN = 300


def bereinigen(text: str) -> str:
    """Einzeilig, ohne führende Markdown-Zeichen (der Text landet später in einem Prompt)."""
    return " ".join((text or "").split()).lstrip("#>*- ").strip()


def merken(db: Datenbank, text: str, max_anzahl: int, quelle: str = "befehl", gespraech: str = "",
           jetzt: datetime | None = None) -> tuple[str, int | None, str]:
    """(status, id, text); status: neu | doppelt | leer | zu_lang | voll."""
    t = bereinigen(text)
    if not t:
        return "leer", None, ""
    if len(t) > MAX_ZEICHEN:
        return "zu_lang", None, t
    for fid, alt in db.sql.execute("SELECT id, text FROM fakten WHERE aktiv = 1").fetchall():
        if alt.casefold().rstrip(".!") == t.casefold().rstrip(".!"):
            return "doppelt", fid, alt
    if anzahl(db) >= max_anzahl:
        return "voll", None, t
    cur = db.sql.execute("INSERT INTO fakten (text, quelle, gespraech, erstellt) VALUES (?, ?, ?, ?)",
                         (t, quelle, gespraech, (jetzt or datetime.now()).isoformat(timespec="seconds")))
    db.sql.commit()
    return "neu", cur.lastrowid, t


def liste(db: Datenbank) -> list[dict]:
    return [{"id": i, "text": t, "quelle": q, "erstellt": datetime.fromisoformat(e)}
            for i, t, q, e in db.sql.execute(
                "SELECT id, text, quelle, erstellt FROM fakten WHERE aktiv = 1 ORDER BY id").fetchall()]


def anzahl(db: Datenbank) -> int:
    return db.sql.execute("SELECT COUNT(*) FROM fakten WHERE aktiv = 1").fetchone()[0]


def vergessen(db: Datenbank, fid: int) -> str | None:
    """Fakt deaktivieren. Rückgabe: sein Text oder None, wenn es ihn nicht (mehr) gibt."""
    z = db.sql.execute("SELECT text FROM fakten WHERE id = ? AND aktiv = 1", (fid,)).fetchone()
    if not z:
        return None
    db.sql.execute("UPDATE fakten SET aktiv = 0, vergessen = ? WHERE id = ?",
                   (datetime.now().isoformat(timespec="seconds"), fid))
    db.sql.commit()
    return z[0]


def alle_vergessen(db: Datenbank) -> int:
    n = db.sql.execute("UPDATE fakten SET aktiv = 0, vergessen = ? WHERE aktiv = 1",
                       (datetime.now().isoformat(timespec="seconds"),)).rowcount
    db.sql.commit()
    return n


# --- Wohnort ------------------------------------------------------------------------------------
# Nur feste Satzformen, damit „Ich wohne in der Nähe von …“ oder „Mein Bruder wohnt in Köln“ nicht zählen.
_WOHNORT = re.compile(
    r"^\s*(?:ich\s+(?:wohne|lebe)\s+(?:jetzt\s+)?in|mein(?:e)?\s+(?:wohnort|heimatort|heimatstadt|stadt|standort)\s+ist"
    r"|(?:wohnort|heimatort|heimatstadt|standort)\s*:)\s*"
    r"(?P<ort>[A-Za-zÄÖÜäöüß][A-Za-zÄÖÜäöüß.'\- ]{1,40}?)\s*[.!]?\s*$", re.I)
_KEIN_ORT = re.compile(r"\b(?:der|die|das|nähe|nahe|bei|von|vor|zwischen|ungefähr|ca|etwa|manchmal|oft|gern|gerne|und|oder)\b",
                       re.I)
_KLEIN = {"am", "im", "an", "in", "bei", "ob", "auf", "unter", "zur", "zum"}


def ort_aus_fakt(text: str) -> str | None:
    """Ort aus „Ich wohne/lebe in X“, „Mein Wohnort/Heimatort/Stadt ist X“, „Wohnort: X“, sonst None."""
    m = _WOHNORT.match(bereinigen(text))
    if not m:
        return None
    ort = " ".join(m.group("ort").split()).strip(" .'-")
    if not ort or len(ort.split()) > 3 or _KEIN_ORT.search(ort):
        return None
    return " ".join(w if (not w.islower() or w in _KLEIN) else w.capitalize() for w in ort.split())


def wohnort(db: Datenbank) -> str:
    """Ort aus dem jüngsten Fakt mit Ortsangabe, sonst leer (dann gilt [werkzeuge] heimatort)."""
    for (t,) in db.sql.execute("SELECT text FROM fakten WHERE aktiv = 1 ORDER BY id DESC").fetchall():
        if ort := ort_aus_fakt(t):
            return ort
    return ""


# --- Für den Kontext ------------------------------------------------------------------------------

async def laden(z: Zustand, db: Datenbank, config: Config, reranker=None) -> None:
    """Füllt zustand.fakten und .heimatort. Bei vielen Fakten wählt der Reranker; fällt er aus, kommen die
    jüngsten mit (Eingriff fakten.ohne_reranker)."""
    fk = config.fakten
    if not (fk.aktiv and config.memory.aktiv):
        return
    z.heimatort = wohnort(db)
    alle = [f["text"] for f in liste(db)]
    if len(alle) <= fk.alle_bis:
        z.fakten = alle
        return
    schritt = Schritt("fakten")
    z.schritte.append(schritt)
    beginn = datetime.now()
    try:
        if reranker is None:
            raise DienstFehler("Reranker", "nicht verbunden")
        reihenfolge = await reranker.sortieren(z.frage, alle)
        z.fakten = [alle[i] for _, i in reihenfolge[:fk.auswahl]]
    except DienstFehler as e:
        z.eingriff("fakten.ohne_reranker", e.meldung, f"die {fk.auswahl} jüngsten von {len(alle)}")
        z.fakten = alle[-fk.auswahl:]
    schritt.dauer_ms = (datetime.now() - beginn).total_seconds() * 1000
