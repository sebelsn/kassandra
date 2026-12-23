"""Memory Etappe 4: Langzeitsuche über andere Gespräche."""

from datetime import datetime, timedelta

from kassandra import config
from kassandra.memory import langzeit
from kassandra.memory.datenbank import Datenbank
from kassandra.modell.verbindung import DienstFehler
from kassandra.pipeline import kontext
from kassandra.zustand import Analyse, Turn, Zustand

T0 = datetime(2026, 12, 21, 10, 0)
WOERTER = ["kondensator", "strom", "wetter", "regen", "katze", "futter", "kuchen", "mehl",
           "hochbeet", "holz", "lärche", "lasur", "erde", "nochmal", "hatte"]


class _Embedding:
    def __init__(self, fehler=False, dimension=None):
        self.fehler, self.dimension, self.aufrufe = fehler, dimension, 0

    async def dicht(self, texte):
        self.aufrufe += 1
        if self.fehler:
            raise DienstFehler("Embedding", "weg")
        raus = []
        for t in texte:
            t = t.lower()
            v = [float(t.count(w)) for w in WOERTER] + [0.1]
            raus.append(v[:self.dimension] if self.dimension else v)
        return raus


class _Reranker:
    async def bewerten(self, frage, texte):
        f = set(frage.lower().replace("?", "").split())
        return [len(f & set(t.lower().replace(".", " ").replace("?", " ").split())) / 4 for t in texte]

    async def sortieren(self, frage, texte):
        return sorted(((w, i) for i, w in enumerate(await self.bewerten(frage, texte))), reverse=True)


def _k(**werte):
    k = config.Config()
    for n, w in werte.items():
        setattr(k.memory, n, w)
    return k


async def _db_mit_turns(emb, k):
    db = Datenbank(":memory:")
    for i, (g, f, a) in enumerate([
            ("a", "Was ist ein Kondensator?", "Ein Kondensator speichert elektrischen Strom kurzzeitig."),
            ("a", "Wofür braucht man den Kondensator?", "Zum Glätten von Strom in Netzteilen."),
            ("b", "Wie wird das Wetter?", "Morgen gibt es Regen."),
            ("c", "Was frisst meine Katze am liebsten?", "Katzen mögen Futter mit viel Fleisch."),
            ("jetzt", "Wie viel Mehl für den Kuchen?", "250 g Mehl.")]):
        db.turn_speichern(g, Turn(zeit=T0 - timedelta(days=5 - i), frage=f, antwort=a))
    assert await langzeit.nachholen(db, emb, k) == 5
    return db


async def test_abrufen_findet_anderes_gespraech():
    k, emb = _k(langzeit_min_bewertung=0.2), _Embedding()
    db = await _db_mit_turns(emb, k)
    z = Zustand(frage="Wir hatten doch über den Kondensator gesprochen – wofür braucht man den?", gespraech="jetzt", zeit=T0)
    await langzeit.abrufen(z, db, emb, _Reranker(), k)
    assert [e["frage"] for e in z.erinnerungen] == ["Was ist ein Kondensator?", "Wofür braucht man den Kondensator?"]
    assert z.erinnerungen[0]["zeit"] == "2026-12-16T10:00" and not z.fehler
    # eigenes Gespräch zählt nicht (das deckt gespraechsstand.py ab)
    z = Zustand(frage="Wie viel Mehl für den Kuchen?", gespraech="jetzt", zeit=T0)
    await langzeit.abrufen(z, db, emb, _Reranker(), k)
    assert not z.erinnerungen


async def test_neues_thema_ohne_reranker_und_schwellen():
    k, emb = _k(), _Embedding()
    db = await _db_mit_turns(emb, k)

    class Verboten:
        async def bewerten(self, *a):
            raise AssertionError("Reranker bei neuem Thema aufgerufen")
    z = Zustand(frage="Erzähl mir etwas über Vulkane.", gespraech="neu", zeit=T0)
    await langzeit.abrufen(z, db, emb, Verboten(), k)
    assert not z.erinnerungen
    z = Zustand(frage="Kondensator?", gespraech="neu", zeit=T0)
    await langzeit.abrufen(z, db, emb, _Reranker(), _k(langzeit_min_bewertung=0.9))
    assert not z.erinnerungen                                # Reranker zu unsicher: er entscheidet allein
    z = Zustand(frage="Was ist ein Kondensator für Strom?", gespraech="neu", zeit=T0)
    await langzeit.abrufen(z, db, emb, _Reranker(), _k(langzeit_max=1))
    assert len(z.erinnerungen) == 1


async def test_fehler_und_modellwechsel():
    k = _k()
    db = await _db_mit_turns(_Embedding(), k)
    z = Zustand(frage="Kondensator?", gespraech="neu", zeit=T0)
    await langzeit.abrufen(z, db, _Embedding(fehler=True), _Reranker(), k)
    assert not z.erinnerungen and z.fehler == ["erinnerung_suchen: weg"]
    z = Zustand(frage="Kondensator?", gespraech="neu", zeit=T0)
    await langzeit.abrufen(z, db, _Embedding(dimension=4), _Reranker(), k)
    assert "passen nicht zum Modell" in z.fehler[0]
    k.embedding.modell = "anderes-modell"                    # Vektoren eines anderen Modells werden nicht verglichen
    z = Zustand(frage="Kondensator?", gespraech="neu", zeit=T0)
    await langzeit.abrufen(z, db, _Embedding(), _Reranker(), k)
    assert not z.erinnerungen and not z.fehler
    k = _k(langzeit=False)
    z = Zustand(frage="Kondensator?", gespraech="neu", zeit=T0)
    await langzeit.abrufen(z, db, _Embedding(), _Reranker(), k)
    assert not z.schritte


async def test_speichern_holt_nach_und_vergessen_loescht():
    k = _k()
    with Datenbank(":memory:") as db:
        db.turn_speichern("x", Turn(zeit=T0, frage="Kondensator?", antwort="Speichert Strom."))
        z = Zustand(frage="Katze?", gespraech="x", zeit=T0, antwort="Mag Futter.")
        await langzeit.speichern(z, db, _Embedding(fehler=True), k)
        assert "beim nächsten Mal" in z.fehler[0]
        db.turn_speichern("x", Turn(zeit=T0, frage="Katze?", antwort="Mag Futter."))
        await langzeit.speichern(z, db, _Embedding(), k)
        assert db.sql.execute("SELECT COUNT(*) FROM vektoren").fetchone()[0] == 4   # je Turn: Frage und Turn
        db.vergessen("x")
        assert db.sql.execute("SELECT COUNT(*) FROM vektoren").fetchone()[0] == 0


def test_kontext_mit_erinnerungen():
    e = {"zeit": "2026-12-16T10:00", "frage": "Was ist ein Kondensator?", "antwort": "Er speichert Strom.",
         "aehnlichkeit": 0.8, "bewertung": 0.7}
    z = Zustand(frage="Und wofür?", zeit=T0, erinnerungen=[e], analyse=Analyse(typ="frage"))
    t = kontext.bauen(z)
    assert ("#### Erinnerungen an frühere Gespräche (Hintergrund, keine geprüfte Quelle)\n"
            "- am 16.12.2026: Nutzer: Was ist ein Kondensator? → Kassandra: Er speichert Strom.") in t
    assert "KEINE verbindliche Faktenquelle" in t.split("### Regeln")[1]
    z.analyse.typ = "abschluss"
    assert "Erinnerungen an" not in kontext.bauen(z)


async def test_frage_vektor_findet_was_die_lange_antwort_verwaessert():
    k, emb = _k(langzeit_min_bewertung=0.0), _Embedding()
    with Datenbank(":memory:") as db:
        db.turn_speichern("alt", Turn(zeit=T0 - timedelta(days=3), frage="Meine Katze mag Futter.",
                                      antwort="Kuchen " * 30 + "Mehl " * 30))
        await langzeit.nachholen(db, emb, k)
        z = Zustand(frage="Was mag meine Katze?", gespraech="neu", zeit=T0)
        await langzeit.abrufen(z, db, emb, _Reranker(), k)
        assert z.erinnerungen and z.erinnerung_kandidaten[0]["aehnlichkeit_frage"] > 0.6   # über die Antwort allein: fast 0


def test_alte_vektortabelle_wird_neu_aufgebaut(tmp_path):
    import sqlite3
    pfad = tmp_path / "k.db"
    alt = sqlite3.connect(pfad)
    alt.execute("CREATE TABLE vektoren (turn_id INTEGER PRIMARY KEY, modell TEXT, vektor BLOB)")
    alt.execute("INSERT INTO vektoren VALUES (1, 'm', x'00')")
    alt.commit()
    alt.close()
    with Datenbank(pfad) as db:
        spalten = [z[1] for z in db.sql.execute("PRAGMA table_info(vektoren)").fetchall()]
        assert "art" in spalten and db.sql.execute("SELECT COUNT(*) FROM vektoren").fetchone()[0] == 0


async def test_graph_kanten_und_nachbarn():
    from kassandra.memory import graph
    k, emb = _k(langzeit_min_bewertung=0.2, langzeit_kante=0.3, langzeit_kandidaten=1), _Embedding()
    with Datenbank(":memory:") as db:
        for g, f, a in [("h1", "Ich baue ein Hochbeet. Welches Holz?", "Lärche Holz für das Hochbeet."),
                        ("h2", "Wie schütze ich Lärche?", "Mit Lasur schützt du Lärche Holz am Hochbeet."),
                        ("k", "Was ist ein Kondensator?", "Er speichert Strom.")]:
            db.turn_speichern(g, Turn(zeit=T0 - timedelta(days=2), frage=f, antwort=a))
        await langzeit.nachholen(db, emb, k)
        assert graph.nachholen(db, k.embedding.modell, k.memory.langzeit_kante) == 3
        assert graph.nachholen(db, k.embedding.modell, k.memory.langzeit_kante) == 0      # schon fertig
        kanten = db.sql.execute("SELECT a, b FROM kanten").fetchall()
        assert (1, 2) in kanten and not any(3 in kante for kante in kanten)               # Kondensator: keine Kante
        z = Zustand(frage="Was hatten wir zum Hochbeet besprochen?", gespraech="neu", zeit=T0,
                    analyse=Analyse(thema="Hochbeet", begriffe=["Hochbeet"]))
        await langzeit.abrufen(z, db, emb, _Reranker(), k)
        assert z.erinnerung_suche == "Hochbeet"
        wege = {e["frage"]: e["weg"] for e in z.erinnerungen}
        assert wege == {"Ich baue ein Hochbeet. Welches Holz?": "ähnlich", "Wie schütze ich Lärche?": "kante"}
        assert next(e for e in z.erinnerungen if e["weg"] == "kante")["ueber"].startswith("Ich baue ein Hochbeet")
        db.vergessen("h2")
        assert db.sql.execute("SELECT COUNT(*) FROM kanten").fetchone()[0] == 0


def test_suchbegriff_aus_der_analyse():
    z = Zustand(frage="Was hatten wir zu meinem Hochbeet schon alles besprochen?")
    assert langzeit.suchbegriff(z) == z.frage                                 # ohne Analyse: die Frage
    z.analyse = Analyse(thema="Schneckenabwehr im Hochbeet", begriffe=["Schnecken", "Hochbeet", "Salat"])
    assert langzeit.suchbegriff(z) == "Schneckenabwehr im Hochbeet: Salat"     # Begriffe, die schon im Thema stehen, entfallen
    z.analyse = Analyse(thema="Datum im März", begriffe=[])
    assert langzeit.suchbegriff(z) == "Datum im März"


async def test_satzform_allein_gibt_nicht_frei():
    # Frage allein sehr ähnlich („Was hatte … nochmal“), Inhalt nicht: hohe Ähnlichkeit allein gibt nichts frei
    k, emb = _k(langzeit_min_aehnlichkeit=0.5, langzeit_min_bewertung=1.1), _Embedding()
    with Datenbank(":memory:") as db:
        db.turn_speichern("j", Turn(zeit=T0 - timedelta(days=1), frage="Was hatte mir Jens nochmal empfohlen?",
                                    antwort="Kuchen Kuchen Kuchen Mehl Mehl Mehl Kuchen"))
        await langzeit.nachholen(db, emb, k)
        z = Zustand(frage="Was hatte ich mir nochmal für den Garten überlegt?", gespraech="neu", zeit=T0)
        await langzeit.abrufen(z, db, emb, _Reranker(), k)
        kand = z.erinnerung_kandidaten[0]
        assert kand["aehnlichkeit_frage"] >= 0.6
        assert not z.erinnerungen


async def test_frage_oder_thema_genuegt():
    class Zwei:
        """Wie gemessen: gegen die Frage hoch, gegen das Thema niedrig – und umgekehrt."""
        async def bewerten(self, frage, texte):
            return [0.95 if frage.startswith("Wie lange") and "Kondensator" in t else
                    0.9 if frage == "Strom" and "Netzteilen" in t else 0.0 for t in texte]
    k, emb = _k(), _Embedding()
    db = await _db_mit_turns(emb, k)
    z = Zustand(frage="Wie lange hält ein Kondensator Strom?", gespraech="neu", zeit=T0,
                analyse=Analyse(thema="Strom", begriffe=[]))
    await langzeit.abrufen(z, db, emb, Zwei(), k)
    werte = {e["frage"]: (e["bewertung_frage"], e["bewertung_thema"]) for e in z.erinnerungen}
    assert werte == {"Was ist ein Kondensator?": (0.95, 0.0), "Wofür braucht man den Kondensator?": (0.95, 0.9)}


def test_vergessenskurve():
    from kassandra.memory.staerke import behalten
    t = datetime(2026, 1, 1)
    assert behalten(t, None, 0, t, 30) == 1.0
    assert round(behalten(t, None, 0, t + timedelta(days=30), 30), 3) == 0.368       # e^-1
    assert round(behalten(t, None, 1, t + timedelta(days=30), 30), 3) == 0.607       # ein Abruf: doppelt so stark
    assert behalten(t, t + timedelta(days=100), 0, t + timedelta(days=100), 30) == 1.0   # Abruf setzt die Zeit zurück


async def test_vergessene_werden_nicht_gesucht_und_abruf_staerkt():
    k, emb = _k(langzeit_min_bewertung=0.2), _Embedding()
    db = await _db_mit_turns(emb, k)
    spaet = T0 + timedelta(days=200)                                  # ohne Abruf: längst vergessen
    z = Zustand(frage="Was ist ein Kondensator?", gespraech="neu", zeit=spaet)
    await langzeit.abrufen(z, db, emb, _Reranker(), k)
    assert not z.erinnerungen and not z.erinnerung_kandidaten
    z = Zustand(frage="Was ist ein Kondensator?", gespraech="neu", zeit=T0)
    await langzeit.abrufen(z, db, emb, _Reranker(), k)
    assert z.erinnerungen
    abrufe = dict(db.sql.execute("SELECT frage, abrufe FROM turns").fetchall())
    assert abrufe["Was ist ein Kondensator?"] == 1 and abrufe["Wie wird das Wetter?"] == 0


async def test_stichwortsuche_findet_seltenen_namen():
    from kassandra.memory import stichworte
    k, emb = _k(langzeit_min_aehnlichkeit=0.99, langzeit_min_bewertung=0.2), _Embedding()
    with Datenbank(":memory:") as db:
        db.turn_speichern("alt", Turn(zeit=T0 - timedelta(days=1), frage="Mein Kollege Jens empfiehlt Stoizismus.",
                                      antwort="Stoizismus ist eine Philosophie."))
        await langzeit.nachholen(db, emb, k)
        assert stichworte.nachholen(db) == 1 and stichworte.nachholen(db) == 0
        assert stichworte.suchwoerter("Was hatte mir Jens nochmal empfohlen?") == ["jens"]
        z = Zustand(frage="Was hatte mir Jens nochmal empfohlen?", gespraech="neu", zeit=T0)
        await langzeit.abrufen(z, db, emb, _Reranker(), k)             # Embedding allein: unter der Schwelle
        assert [(e["frage"], e["weg"]) for e in z.erinnerungen] == [("Mein Kollege Jens empfiehlt Stoizismus.", "stichwort")]
        db.vergessen("alt")
        assert db.sql.execute("SELECT COUNT(*) FROM stichworte").fetchone()[0] == 0


async def test_nur_stichwort_bei_mehreren_turns():
    # Regression 21.12.2026: Embedding unter der Schwelle, Stichwortsuche trifft einen von mehreren Turns –
    # die Protokoll-Liste der Kandidaten war länger als die Auswahl (IndexError).
    k, emb = _k(langzeit_min_aehnlichkeit=0.99, langzeit_min_bewertung=0.2), _Embedding()
    db = await _db_mit_turns(emb, k)
    db.turn_speichern("j", Turn(zeit=T0 - timedelta(days=1), frage="Mein Kollege Jens empfiehlt Stoizismus.",
                                antwort="Eine Philosophie."))
    await langzeit.nachholen(db, emb, k)
    from kassandra.memory import stichworte
    stichworte.nachholen(db)
    z = Zustand(frage="Was hatte mir Jens nochmal empfohlen?", gespraech="neu", zeit=T0)
    await langzeit.abrufen(z, db, emb, _Reranker(), k)
    assert [e["weg"] for e in z.erinnerungen] == ["stichwort"] and not z.fehler
    assert [c["quelle"] for c in z.erinnerung_kandidaten] == ["stichwort"]
