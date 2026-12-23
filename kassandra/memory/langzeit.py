"""Langzeitsuche: Erinnerungen aus ANDEREN Gesprächen („Wir hatten doch letzte Woche über Kondensatoren gesprochen“).

Das laufende Gespräch deckt schon gespraechsstand.py ab (letzte Turns + Kurzfassung); hier geht es nur um
frühere, andere Gespräche. Ablauf je Frage:
  1. (parallel zur Analyse) Embedding der Frage, Kosinus-Ähnlichkeit zu allen gespeicherten Turns anderer
     Gespräche, dazu die Nachbarn der ähnlichsten im Graphen (graph.py)
  2. ist selbst der ähnlichste unter [memory] langzeit_min_aehnlichkeit: neues Thema, fertig (kein Reranker-Aufruf)
  2b. noch in Schritt 1: der Reranker bewertet die Kandidaten gegen die Originalfrage
  3. (nach der Analyse) und gegen Thema und Begriffe der Analyse. Der Reranker entscheidet allein: was in einer der
     beiden Bewertungen ab langzeit_min_bewertung liegt, kommt mit (höchstens langzeit_max). Die Ähnlichkeit
     allein entscheidet nie: Vektoren erkennen auch die Satzform wieder („Was hatte … nochmal“, „Wie lange …“).
Gespeichert werden je Turn zwei Vektoren: die Frage allein und Frage + Antwort. Gesucht wird mit dem besseren
von beiden (# Regel: langzeit.zwei_vektoren). Turns ohne Vektoren
(Dienst war weg) holt nachholen() beim nächsten Speichern nach.

Dazu: der Graph (Kanten zwischen ähnlichen Turns, graph.py), die Stichwortsuche (stichworte.py) als weitere
Quelle für Kandidaten, die Vergessenskurve (staerke.py) für Reihenfolge und Vergessen, Themen mit Zusammenfassungen
(themen.py) als eigene Kandidaten.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from ..config import Config
from ..modell.verbindung import DienstFehler
from ..zustand import Schritt, Turn, Zustand
from . import graph, staerke, stichworte, themen
from .datenbank import Datenbank
from .kurzfassung import kern

MAX_ZEICHEN = 1500        # so viel von Frage + Antwort geht ins Embedding (etwa 400 Tokens)
NACHHOLEN_JE_MAL = 20


def text_fuer(frage: str, antwort: str) -> str:
    return f"Nutzer: {' '.join(frage.split())}\nKassandra: {' '.join(antwort.split())}"[:MAX_ZEICHEN]


def _modell(config: Config) -> str:
    return config.embedding.modell


async def nachholen(db: Datenbank, embedding, config: Config) -> int:
    """Vektoren für Turns, die noch keinen haben (jüngste zuerst). Rückgabe: Anzahl. Wirft DienstFehler."""
    zeilen = db.sql.execute(
        "SELECT t.id, t.frage, t.antwort FROM turns t LEFT JOIN vektoren v ON v.turn_id = t.id AND v.modell = ? "
        "WHERE v.turn_id IS NULL AND t.antwort != '' ORDER BY t.id DESC LIMIT ?",
        (_modell(config), NACHHOLEN_JE_MAL)).fetchall()
    if not zeilen:
        return 0
    texte = [" ".join(f.split())[:MAX_ZEICHEN] for _, f, _ in zeilen] + [text_fuer(f, a) for _, f, a in zeilen]
    vektoren = await embedding.dicht(texte)
    n = len(zeilen)
    db.sql.executemany("INSERT OR REPLACE INTO vektoren (turn_id, art, modell, vektor) VALUES (?, ?, ?, ?)",
                       [(i, art, _modell(config), np.asarray(v, dtype=np.float32).tobytes())
                        for art, teil in (("frage", vektoren[:n]), ("turn", vektoren[n:]))
                        for (i, _, _), v in zip(zeilen, teil)])
    db.sql.commit()
    return n


async def speichern(z: Zustand, db: Datenbank, embedding, config: Config, modell=None) -> None:
    """Nach dem Speichern des Turns: Stichworte, Vektoren, Kanten und Themen nachtragen."""
    if not (config.memory.aktiv and config.memory.langzeit) or embedding is None or not z.antwort:
        return
    schritt = Schritt("langzeit_speichern")
    z.schritte.append(schritt)
    beginn = time.monotonic()
    stichworte.nachholen(db)
    try:
        await nachholen(db, embedding, config)
    except DienstFehler as e:
        schritt.fehler = f"{e.meldung} – der Turn bekommt seinen Vektor beim nächsten Mal"
    graph.nachholen(db, _modell(config), config.memory.langzeit_kante)
    schritt.dauer_ms = (time.monotonic() - beginn) * 1000
    await themen.aktualisieren(z, db, modell, embedding, config)


def _kandidaten(db: Datenbank, z: Zustand, config: Config) -> tuple[list[int], list[Turn], np.ndarray, np.ndarray,
                                                                     np.ndarray]:
    """Nicht vergessene Turns anderer Gespräche mit beiden Vektoren:
    (IDs, Turns, Matrix der Fragen, Matrix Frage + Antwort, Behalten R je Turn)."""
    mc, modell = config.memory, _modell(config)
    zeilen = db.sql.execute(
        "SELECT t.id, t.zeit, t.frage, t.antwort, f.vektor, g.vektor, t.abrufe, t.zuletzt FROM turns t "
        "JOIN vektoren f ON f.turn_id = t.id AND f.art = 'frage' AND f.modell = ? "
        "JOIN vektoren g ON g.turn_id = t.id AND g.art = 'turn' AND g.modell = ? "
        "WHERE t.gespraech != ? AND t.zeit <= ? AND t.antwort != ''",
        (modell, modell, z.gespraech, z.zeit.isoformat(timespec="seconds"))).fetchall()
    behalten = [staerke.behalten(datetime.fromisoformat(r[1]), datetime.fromisoformat(r[7]) if r[7] else None,
                                 r[6], z.zeit, mc.langzeit_halten_tage) for r in zeilen]
    zeilen = [(r, b) for r, b in zip(zeilen, behalten) if b >= mc.langzeit_vergessen]
    if not zeilen:
        leer = np.zeros((0, 0), dtype=np.float32)
        return [], [], leer, leer, np.zeros(0)
    ids = [r[0] for r, _ in zeilen]
    turns = [Turn(zeit=datetime.fromisoformat(r[1]), frage=r[2], antwort=r[3]) for r, _ in zeilen]
    fragen = np.vstack([np.frombuffer(r[4], dtype=np.float32) for r, _ in zeilen])
    ganz = np.vstack([np.frombuffer(r[5], dtype=np.float32) for r, _ in zeilen])
    return ids, turns, fragen, ganz, np.array([b for _, b in zeilen])


def _kosinus(frage: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    norm = np.linalg.norm(matrix, axis=1) * (np.linalg.norm(frage) or 1.0)
    return (matrix @ frage) / np.where(norm == 0, 1.0, norm)


def _eintrag(t: Turn, sf: float, st: float, **mehr) -> dict:
    antwort = t.antwort if mehr.get("art") == "thema" else kern(t.antwort)    # Themen: die ganze Zusammenfassung
    return {"zeit": t.zeit.isoformat(timespec="minutes"), "frage": t.frage, "antwort": antwort,
            "aehnlichkeit": round(max(sf, st), 3), "aehnlichkeit_frage": round(sf, 3),
            "aehnlichkeit_turn": round(st, 3), **mehr}


@dataclass
class Vorauswahl:
    """Ergebnis von Schritt 1: Kandidaten nach Ähnlichkeit, samt Nachbarn im Graphen."""
    turns: list[Turn]
    sf: list[float]                 # Ähnlichkeit zur Frage allein
    st: list[float]                 # Ähnlichkeit zu Frage + Antwort
    ids: list[int]
    db: Datenbank
    quelle: list[str]               # ähnlich | kante | stichwort
    ueber: list[str]                # bei kante: über welchen Turn
    r_frage: list[float]            # Reranker gegen die Originalfrage („beantwortet es die Frage?“)
    texte: list[str]                # was der Reranker zu sehen bekommt


async def vorauswaehlen(z: Zustand, db: Datenbank, embedding, config: Config, reranker=None) -> Vorauswahl | None:
    """Schritt 1, parallel zur Analyse: die ähnlichsten Turns anderer Gespräche und ihre Nachbarn im Graphen,
    dazu schon die Bewertung des Rerankers gegen die Originalfrage. None, wenn es nichts Ähnliches gibt
    (neues Thema) – dann wird auch kein Reranker gefragt."""
    mc = config.memory
    if not (mc.aktiv and mc.langzeit) or embedding is None or not z.frage.strip():
        return None
    schritt = Schritt("erinnerung_suchen")
    z.schritte.append(schritt)
    beginn = time.monotonic()
    try:
        ids, turns, fragen, ganz, behalten = _kandidaten(db, z, config)
        if not turns:
            return None
        frage = np.asarray((await embedding.dicht([z.frage]))[0], dtype=np.float32)
        if fragen.shape[1] != frage.shape[0]:
            schritt.fehler = f"gespeicherte Vektoren ({fragen.shape[1]}) passen nicht zum Modell ({frage.shape[0]})"
            return None
        sf, st = _kosinus(frage, fragen), _kosinus(frage, ganz)
        aehnlich = np.maximum(sf, st)
        w = mc.langzeit_gewicht_aktualitaet
        rang = (1 - w) * aehnlich + w * behalten               # Reihenfolge: Ähnlichkeit und Aktualität
        stelle = {t: n for n, t in enumerate(ids)}
        samen = [int(n) for n in np.argsort(-rang)[:mc.langzeit_kandidaten]]
        treffer = [stelle[i] for i in stichworte.suchen(db, z.frage, z.gespraech, z.zeit.isoformat(timespec="seconds"),
                                                         mc.langzeit_stichworte) if i in stelle]
        z.erinnerung_kandidaten = [{"frage": turns[n].frage[:120], "aehnlichkeit_frage": round(float(sf[n]), 3),
                                    "aehnlichkeit_turn": round(float(st[n]), 3), "quelle": "ähnlich"} for n in samen[:5]]
        themen_treffer = _themen(db, z, config, frage)          # [(sim, thema_id, titel, text, turns, zeit)]
        if aehnlich.max() < mc.langzeit_min_aehnlichkeit:
            if not treffer and not themen_treffer:
                return None                                  # neues Thema
            samen = []                                       # nur Stichwortsuche oder Themen haben etwas gefunden
        nachbarn = [(stelle[n], ueber) for n, _, ueber in
                    graph.nachbarn(db, [ids[i] for i in samen], mc.langzeit_kante) if n in stelle]
        auswahl = samen + [n for n in treffer if n not in samen]
        auswahl += [n for n, _ in nachbarn[:mc.langzeit_kandidaten] if n not in auswahl]
        ueber = {n: turns[stelle[u]].frage[:80] if u in stelle else "" for n, u in nachbarn}
        v = Vorauswahl(turns=[turns[n] for n in auswahl], sf=[float(sf[n]) for n in auswahl],
                       st=[float(st[n]) for n in auswahl], ids=[ids[n] for n in auswahl], db=db,
                       quelle=["ähnlich" if n in samen else "stichwort" if n in treffer else "kante" for n in auswahl],
                       ueber=[ueber.get(n, "") for n in auswahl], r_frage=[],
                       texte=[text_fuer(turns[n].frage, turns[n].antwort) for n in auswahl])
        for sim, thema_id, titel, text, anzahl, zeit in themen_treffer:   # Themen als weitere Kandidaten
            v.turns.append(Turn(zeit=datetime.fromisoformat(zeit), frage=f"Thema „{titel}“ ({anzahl} Gespräche)",
                                antwort=text))
            v.sf.append(sim)
            v.st.append(sim)
            v.ids.append(-thema_id)                          # negativ: kein Turn (staerke.abgerufen überspringt)
            v.quelle.append("thema")
            v.ueber.append("")
            v.texte.append(f"Thema „{titel}“: {text}")
        # Protokoll: die ersten fünf der tatsächlichen Auswahl, dazu alle Themen
        sichtbar = list(range(min(5, len(auswahl)))) + [i for i, q in enumerate(v.quelle) if q == "thema"]
        z.erinnerung_kandidaten = [{"frage": v.turns[i].frage[:120], "aehnlichkeit_frage": round(v.sf[i], 3),
                                    "aehnlichkeit_turn": round(v.st[i], 3), "quelle": v.quelle[i], "stelle": i}
                                   for i in sichtbar]
        if reranker is None:
            raise DienstFehler("Reranker", "nicht verbunden")
        v.r_frage = [float(w) for w in await reranker.bewerten(z.frage, v.texte)]
        return v
    except DienstFehler as e:
        schritt.fehler = e.meldung
        return None
    finally:
        schritt.dauer_ms = (time.monotonic() - beginn) * 1000


def _themen(db: Datenbank, z: Zustand, config: Config, frage: np.ndarray) -> list[tuple]:
    """Die ähnlichsten Themen (höchstens 3) ab langzeit_min_aehnlichkeit."""
    mc = config.memory
    if not mc.themen:
        return []
    zeilen = themen.kandidaten(db, z.gespraech, _modell(config))
    zeilen = [r for r in zeilen if len(r[5]) == frage.shape[0] * 4]
    if not zeilen:
        return []
    sims = _kosinus(frage, np.vstack([np.frombuffer(r[5], dtype=np.float32) for r in zeilen]))
    raus = sorted(((float(s), r[0], r[1], r[2], r[3], r[4]) for s, r in zip(sims, zeilen)), reverse=True)
    z.erinnerung_themen = [{"titel": r[2], "turns": r[4], "aehnlichkeit": round(r[0], 3)} for r in raus[:3]]
    return [r for r in raus[:3] if r[0] >= mc.langzeit_min_aehnlichkeit]


def suchbegriff(z: Zustand) -> str:
    """Wonach der Reranker bewertet: Thema und Begriffe aus der Analyse, nicht die Originalfrage.
    Mit ihr prüft er, ob ein Gespräch sie BEANTWORTET; fürs Gedächtnis zählt, ob es zum THEMA gehört."""
    # Regel: langzeit.thema_als_suchbegriff
    a = z.analyse
    if a is None or not a.thema.strip():
        return z.frage
    begriffe = [b for b in a.begriffe if b.strip() and b.strip().lower() not in a.thema.lower()]
    return a.thema.strip() + (f": {', '.join(begriffe)}" if begriffe else "")


async def bewerten(z: Zustand, vorauswahl: Vorauswahl | None, reranker, config: Config) -> None:
    """Schritt 2, nach der Analyse: der Reranker bewertet zusätzlich gegen Thema und Begriffe. Eine Erinnerung kommt
    mit, wenn EINE der beiden Bewertungen ab langzeit_min_bewertung liegt – die Originalfrage findet, was die Frage
    beantwortet („Wie lange sollte der Rinderbraten nochmal in den Ofen?“: 0,98, gegen das Thema nur 0,13), das
    Thema findet, was dazugehört („Was hatten wir zum Hochbeet besprochen?“: 0,97, gegen die Frage nur 0,08)."""
    mc = config.memory
    if vorauswahl is None:
        return
    schritt = Schritt("erinnerung_bewerten")
    z.schritte.append(schritt)
    beginn = time.monotonic()
    try:
        if reranker is None:
            raise DienstFehler("Reranker", "nicht verbunden")
        z.erinnerung_suche = suchbegriff(z)
        v = vorauswahl
        if z.erinnerung_suche == z.frage:
            r_thema = list(v.r_frage)
        else:
            r_thema = [float(w) for w in await reranker.bewerten(z.erinnerung_suche, v.texte)]
        bewertet = sorted(((max(a, b), i) for i, (a, b) in enumerate(zip(v.r_frage, r_thema))), reverse=True)
        for k in z.erinnerung_kandidaten:
            n = k["stelle"]
            k["bewertung_frage"], k["bewertung_thema"] = round(v.r_frage[n], 3), round(r_thema[n], 3)
            k["bewertung"] = round(max(v.r_frage[n], r_thema[n]), 3)
        for w, i in bewertet:
            if w < mc.langzeit_min_bewertung or len(z.erinnerungen) >= mc.langzeit_max:
                break
            mehr = {"bewertung": round(w, 3), "bewertung_frage": round(v.r_frage[i], 3),
                    "bewertung_thema": round(r_thema[i], 3), "weg": v.quelle[i],
                    "art": "thema" if v.quelle[i] == "thema" else "turn"}
            if v.quelle[i] == "kante":
                mehr["ueber"] = v.ueber[i]
            z.erinnerungen.append(_eintrag(v.turns[i], v.sf[i], v.st[i], **mehr))
        z.erinnerungen.sort(key=lambda e: e["zeit"])
        staerke.abgerufen(v.db, [v.ids[i] for w, i in bewertet[:len(z.erinnerungen)] if v.ids[i] > 0], z.zeit)
    except DienstFehler as e:
        schritt.fehler = e.meldung                           # ohne Erinnerungen weiter
    finally:
        schritt.dauer_ms = (time.monotonic() - beginn) * 1000


async def abrufen(z: Zustand, db: Datenbank, embedding, reranker, config: Config) -> None:
    """Beide Schritte nacheinander (ohne Analyse dazwischen, z. B. für Tests)."""
    await bewerten(z, await vorauswaehlen(z, db, embedding, config, reranker), reranker, config)
