"""Themen: Turns über starke Kanten bündeln, Zusammenfassung vom Modell, Suche und Kontext."""

import json
from datetime import timedelta

from kassandra.memory import graph, langzeit, themen
from kassandra.memory.datenbank import Datenbank
from kassandra.modell.sprachmodell import Antwort
from kassandra.pipeline import kontext
from kassandra.zustand import Analyse, Turn, Zustand
import re

from test_langzeit import T0, _Embedding, _k


class _Reranker:
    async def bewerten(self, frage, texte):
        f = set(re.findall(r"\w+", frage.lower()))
        return [len(f & set(re.findall(r"\w+", t.lower()))) / 4 for t in texte]


class _Modell:
    def __init__(self):
        self.anfragen = []

    async def chat(self, nachrichten, **kw):
        self.anfragen.append(nachrichten[-1]["content"])
        return Antwort(text=json.dumps({"titel": "Hochbeet im Garten",
                                        "zusammenfassung": "Der Nutzer baut ein Hochbeet; Kassandra empfahl Lärche."}),
                       ende="stop")


async def _db():
    k, emb = _k(langzeit_kante=0.3, themen_schwelle=0.3, langzeit_min_bewertung=0.2, langzeit_max=5), _Embedding()
    db = Datenbank(":memory:")
    for g, f, a in [("h1", "Ich baue ein Hochbeet. Welches Holz?", "Lärche Holz für das Hochbeet."),
                    ("h2", "Wie schütze ich Lärche?", "Mit Lasur schützt du Lärche Holz am Hochbeet."),
                    ("k", "Was ist ein Kondensator?", "Er speichert Strom.")]:
        db.turn_speichern(g, Turn(zeit=T0 - timedelta(days=2), frage=f, antwort=a))
    await langzeit.nachholen(db, emb, k)
    graph.nachholen(db, k.embedding.modell, k.memory.langzeit_kante)
    return db, k, emb


async def test_zuordnen_und_zusammenfassen():
    db, k, emb = await _db()
    geaendert = themen.zuordnen(db, k.memory.themen_schwelle)
    zuordnung = dict(db.sql.execute("SELECT turn_id, thema_id FROM thema_turns").fetchall())
    assert zuordnung[1] == zuordnung[2] != zuordnung[3] and len(geaendert) == 2
    m = _Modell()
    assert await themen.zusammenfassen(db, m, emb, k, zuordnung[1])
    assert not await themen.zusammenfassen(db, m, emb, k, zuordnung[3])        # ein Turn allein: keine Zusammenfassung
    assert len(m.anfragen) == 1 and "Nutzer: Ich baue ein Hochbeet. Welches Holz?" in m.anfragen[0]
    titel, turns, veraltet = db.sql.execute("SELECT titel, turns, veraltet FROM themen WHERE id = ?",
                                            (zuordnung[1],)).fetchone()
    assert (titel, turns, veraltet) == ("Hochbeet im Garten", 2, 0)
    assert themen.zuordnen(db, k.memory.themen_schwelle) == []                # nichts Neues


async def test_aktualisieren_und_suche_findet_thema():
    db, k, emb = await _db()
    z = Zustand(frage="x", gespraech="h1", zeit=T0, antwort="y")
    await themen.aktualisieren(z, db, _Modell(), emb, k)
    assert z.schritte[-1].stufe == "themen" and not z.fehler
    z = Zustand(frage="Was hatte ich mir für mein Hochbeet überlegt?", gespraech="neu", zeit=T0,
                analyse=Analyse(thema="Hochbeet", begriffe=[]))
    await langzeit.abrufen(z, db, emb, _Reranker(), k)
    thema = [e for e in z.erinnerungen if e.get("art") == "thema"]
    assert thema and thema[0]["frage"] == "Thema „Hochbeet im Garten“ (2 Gespräche)"
    assert thema[0]["antwort"] == "Der Nutzer baut ein Hochbeet; Kassandra empfahl Lärche."
    t = kontext.bauen(z)
    assert "- Thema „Hochbeet im Garten“ (2 Gespräche), zuletzt am 19.12.2026: Der Nutzer baut ein Hochbeet" in t
    abrufe = db.sql.execute("SELECT SUM(abrufe) FROM turns").fetchone()[0]
    assert abrufe == len([e for e in z.erinnerungen if e.get("art") == "turn"])  # Themen zählen nicht als Turn-Abruf


async def test_vergessen_macht_thema_veraltet():
    db, k, emb = await _db()
    await themen.aktualisieren(Zustand(frage="x", antwort="y"), db, _Modell(), emb, k)
    db.vergessen("h2")
    assert db.sql.execute("SELECT COUNT(*) FROM themen WHERE veraltet = 1").fetchone()[0] == 1


async def test_vergessenes_steht_nicht_mehr_in_der_zusammenfassung():
    db, k, emb = await _db()
    for thema in themen.zuordnen(db, k.memory.themen_schwelle):
        await themen.zusammenfassen(db, _Modell(), emb, k, thema)
    assert themen.kandidaten(db, "neu", k.embedding.modell)
    db.vergessen("h2")
    assert themen.kandidaten(db, "neu", k.embedding.modell) == []
    assert not db.sql.execute("SELECT 1 FROM themen WHERE zusammenfassung != ''").fetchone()
