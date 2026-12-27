"""Memory Etappe 3: Fakten, Befehle, Wohnort, Auswahl, automatisches Merken."""

from datetime import datetime

from kassandra import befehle, config
from kassandra.memory import fakten, fakten_auto
from kassandra.memory.datenbank import Datenbank
from kassandra.modell.sprachmodell import Antwort
from kassandra.modell.verbindung import DienstFehler
from kassandra.pipeline import kontext
from kassandra.zustand import Analyse, Zustand

T0 = datetime(2026, 12, 20, 21, 0)


def _k(**fakten_werte):
    k = config.Config()
    for n, w in fakten_werte.items():
        setattr(k.fakten, n, w)
    return k


async def _befehl(text, db, k=None):
    z = Zustand(frage=text, zeit=T0)
    assert await befehle.erledigt(z, db, k or _k())
    return z.antwort


async def test_merke_fakten_vergiss(monkeypatch):
    async def ort(name):
        return "ok"
    monkeypatch.setattr(befehle, "_ort_pruefen", ort)
    with Datenbank(":memory:") as db:
        assert "Ich habe mir noch nichts" in await _befehl("/fakten!", db)
        a = await _befehl("/merke! Meine Katze heißt Mimi.", db)
        assert a.startswith("Gemerkt (Nr. 1): Meine Katze heißt Mimi.")
        assert "schon gemerkt (Nr. 1)" in await _befehl("/MERKE!   meine katze heißt mimi", db)
        assert "Das Wetter gilt ab jetzt für Hamburg." in await _befehl("/merke! Ich wohne in Hamburg.", db)
        a = await _befehl("/merke! Ich lebe jetzt in Wolfenbüttel", db)
        assert "für Wolfenbüttel" in a and "Ersetzt Nr. 2." in a
        assert fakten.wohnort(db) == "Wolfenbüttel"
        liste = await _befehl("/fakten!", db)
        assert "Nr. 1: Meine Katze heißt Mimi. (gemerkt am 20.12.2026)" in liste and "Hamburg" not in liste
        assert "Vergessen (Nr. 3): Ich lebe jetzt in Wolfenbüttel" in await _befehl("/vergiss! Nr. 3", db)
        assert fakten.wohnort(db) == ""
        assert "gibt es nicht" in await _befehl("/vergiss! 3", db)
        assert "Vergessen: 1 Fakt." == await _befehl("/vergiss! alle", db)
        assert "zu lang" in await _befehl("/merke! " + "x" * 301, db)
        assert "Schreibe /merke!" in await _befehl("/merke!", db)
        assert "/merke! Satz" in await _befehl("/hilfe!", None)
        a = await _befehl("/Wiki! Eulen", db)
        assert a.startswith("Den Befehl /wiki! kenne ich nicht.") and "/kiwix! Frage" in a
        assert "ausgeschaltet" in await _befehl("/fakten!", db, _k(aktiv=False))
        z = Zustand(frage="Merke dir bitte, dass …", zeit=T0)
        assert not await befehle.erledigt(z, db, _k()) and not z.befehl


async def test_merke_unbekannter_ort(monkeypatch):
    async def ort(name):
        return "unbekannt"
    monkeypatch.setattr(befehle, "_ort_pruefen", ort)
    with Datenbank(":memory:") as db:
        assert "kenne ich nicht" in await _befehl("/merke! Ich wohne in Atlantis.", db)
        assert fakten.anzahl(db) == 0


def test_ort_aus_fakt():
    assert fakten.ort_aus_fakt("Ich wohne in bad saarow.") == "Bad Saarow"
    assert fakten.ort_aus_fakt("Mein Wohnort ist Frankfurt am Main") == "Frankfurt am Main"
    assert fakten.ort_aus_fakt("Wohnort: Leipzig") == "Leipzig"
    assert fakten.ort_aus_fakt("Ich wohne in der Nähe von Berlin.") is None
    assert fakten.ort_aus_fakt("Mein Bruder wohnt in Köln.") is None


def test_voll():
    with Datenbank(":memory:") as db:
        assert fakten.merken(db, "eins", 2)[0] == "neu"
        assert fakten.merken(db, "zwei", 2)[0] == "neu"
        assert fakten.merken(db, "drei", 2)[0] == "voll"
        assert fakten.merken(db, "Eins.", 2)[0] == "doppelt"


class _Reranker:
    def __init__(self, fehler=False):
        self.fehler = fehler

    async def sortieren(self, frage, texte):
        if self.fehler:
            raise DienstFehler("Reranker", "nicht erreichbar")
        return sorted(((1.0 if "Katze" in t else 0.1, i) for i, t in enumerate(texte)), reverse=True)


async def test_laden_alle_oder_auswahl():
    with Datenbank(":memory:") as db:
        for t in ["Ich arbeite im Schichtdienst.", "Meine Katze heißt Mimi.", "Ich wohne in Wolfenbüttel."]:
            fakten.merken(db, t, 60, jetzt=T0)
        z = Zustand(frage="Was frisst meine Katze?", zeit=T0)
        await fakten.laden(z, db, _k(), None)
        assert len(z.fakten) == 3 and z.heimatort == "Wolfenbüttel"
        z = Zustand(frage="Was frisst meine Katze?", zeit=T0)
        await fakten.laden(z, db, _k(alle_bis=2, auswahl=1), _Reranker())
        assert z.fakten == [f"Meine Katze heißt Mimi. (gesagt am {T0:%d.%m.%Y})"] and not z.eingriffe
        z = Zustand(frage="?", zeit=T0)
        await fakten.laden(z, db, _k(alle_bis=2, auswahl=2), _Reranker(fehler=True))
        assert [f.split(" (")[0] for f in z.fakten] == ["Meine Katze heißt Mimi.", "Ich wohne in Wolfenbüttel."]
        assert z.eingriffe[0].regel == "fakten.ohne_reranker" and not z.fehler


def test_kontext_mit_fakten():
    z = Zustand(frage="Was soll ich kochen?", zeit=T0, fakten=["Ich esse kein Fleisch."], analyse=Analyse(typ="frage"))
    t = kontext.bauen(z)
    assert "#### Über den Nutzer (von ihm selbst gesagt)\n- Ich esse kein Fleisch." in t
    assert "gilt die neuere" in t.split("### Regeln")[1]
    z.analyse.typ = "abschluss"
    assert "Über den Nutzer" not in kontext.bauen(z)


def test_kandidaten():
    k = fakten_auto.kandidaten("Hallo! Meine Katze heißt Mimi. Wie wird das Wetter? Ich nehme Tabletten gegen X. "
                               "Das Wetter ist schön. /merke! Ich")
    assert k == ["Meine Katze heißt Mimi."]


class _Modell:
    def __init__(self):
        self.saetze = []

    async def chat(self, nachrichten, **kw):
        satz = nachrichten[-1]["content"]
        self.saetze.append(satz)
        assert kw["json_schema"] == fakten_auto.SCHEMA and kw["temperatur"] == 0.0
        if "Fehler" in satz:
            raise DienstFehler("Sprachmodell", "weg")
        return Antwort(text='{"fakt": "%s"}' % ("ja" if "Katze" in satz or "Auto" in satz else "nein"), ende="stop")


async def test_auto_log_und_an():
    with Datenbank(":memory:") as db:
        z = Zustand(frage="Meine Katze heißt Mimi. Ich bin heute müde. Wie alt werden Katzen?", zeit=T0,
                    analyse=Analyse(typ="frage"), antwort="…")
        m = _Modell()
        await fakten_auto.pruefen(z, db, m, _k(auto="log"))
        assert m.saetze == ["Meine Katze heißt Mimi.", "Ich bin heute müde."]
        assert z.fakten_vorschlag == ["Meine Katze heißt Mimi."] and not z.gemerkt and fakten.anzahl(db) == 0
        z = Zustand(frage="Mein Auto ist ein Golf. Mein Fehler war das.", zeit=T0, analyse=Analyse(typ="bewertung"))
        await fakten_auto.pruefen(z, db, _Modell(), _k(auto="an"))
        assert z.gemerkt == ["Mein Auto ist ein Golf."] and fakten.liste(db)[0]["quelle"] == "auto"
        assert z.schritte[-1].fehler.startswith("1 Urteil(e) fehlgeschlagen")
        aus = Zustand(frage="Meine Katze heißt Mimi.", zeit=T0)
        await fakten_auto.pruefen(aus, db, _Modell(), _k(auto="aus"))
        assert not aus.schritte


def test_vergessenes_ist_wirklich_weg(tmp_path):
    """Früher wurde nur abgeschaltet: Beim Öffnen verschwinden auch solche Reste, die übrigen Nummern bleiben."""
    import sqlite3
    datei = tmp_path / "alt.db"
    alt = sqlite3.connect(datei)
    alt.execute("CREATE TABLE fakten (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, quelle TEXT NOT NULL DEFAULT "
                "'befehl', gespraech TEXT NOT NULL DEFAULT '', erstellt TEXT NOT NULL, aktiv INTEGER NOT NULL DEFAULT 1, vergessen TEXT)")
    alt.executemany("INSERT INTO fakten (text, erstellt, aktiv) VALUES (?, '2026-12-20T10:00:00', ?)",
                    [("Ich mag Geheimtinte.", 0), ("Ich arbeite nachts.", 1), ("Ich sammle Zebrabilder.", 1)])
    alt.commit(), alt.close()
    with Datenbank(datei) as db:
        assert [f["id"] for f in fakten.liste(db)] == [2, 3]
        assert fakten.vergessen(db, 3) == "Ich sammle Zebrabilder." and fakten.vergessen(db, 3) is None
        assert fakten.merken(db, "Ich trinke Tee.", 60)[1] == 4               # Nummern werden nicht neu vergeben
    roh = datei.read_bytes()
    assert b"Geheimtinte" not in roh and b"Zebrabilder" not in roh and b"nachts" in roh
