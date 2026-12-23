"""Memory Etappe 1: Datenbank, Gesprächsstand, Verlauf im Kontext, Befehl mit --gespraech."""

import os
import subprocess
import sys
from datetime import datetime, timedelta

from kassandra import config
from kassandra.memory import gespraechsstand
from kassandra.memory.datenbank import Datenbank
from kassandra.pipeline import kontext
from kassandra.zustand import Analyse, Turn, WerkzeugErgebnis, Zustand
from test_pruefen import WURZEL, _dienste_im_hintergrund

T0 = datetime(2026, 12, 20, 19, 0)
MC = config.MemoryConfig(max_minuten=60)


def _turn(minuten, frage, antwort="ok", **kw):
    return Turn(zeit=T0 + timedelta(minutes=minuten), frage=frage, antwort=antwort, **kw)


def test_datenbank_zeitfenster_und_reihenfolge(ordner):
    with Datenbank(ordner / "sub" / "k.db") as db:
        db.turn_speichern("a", _turn(-120, "uralt"))
        db.turn_speichern("a", _turn(-30, "eins", thema="Wetter", tools=["weather"], begriffe=["Regen"]))
        db.turn_speichern("a", _turn(-20, "zwei"))
        db.turn_speichern("a", _turn(-10, "drei"))
        db.turn_speichern("b", _turn(-5, "anderes Gespräch"))
        db.turn_speichern("a", _turn(+5, "Zukunft"))     # nach der aktuellen Frage: nicht dabei
        turns = db.letzte_turns("a", T0, 3, 60)
        assert [t.frage for t in turns] == ["eins", "zwei", "drei"]
        assert turns[0].tools == ["weather"] and turns[0].begriffe == ["Regen"]
        assert [t.frage for t in db.letzte_turns("a", T0, 10, 60)] == ["eins", "zwei", "drei"]
        assert db.anzahl("a") == 5 and db.anzahl() == 6
        assert db.vergessen("b") == 1 and db.anzahl() == 5


def test_laden_nimmt_stand_vom_letzten_turn_mit_thema():
    with Datenbank(":memory:") as db:
        db.turn_speichern("g", _turn(-6, "Wie weit ist Berlin von Hamburg?", thema="Entfernung",
                                     tools=["vector_distance"], letzter_wert="255 km", begriffe=["a", "b", "c", "d"]))
        db.turn_speichern("g", _turn(-3, "???", thema=""))      # Analyse gescheitert
        z = Zustand(frage="Und in Meilen?", gespraech="g", zeit=T0)
        gespraechsstand.laden(z, db, MC)
        assert z.gespraechsstand.thema == "Entfernung" and z.gespraechsstand.letzter_wert == "255 km"
        assert z.gespraechsstand.begriffe == ["a", "b", "c"]
        assert z.vorherige_fragen == ["Wie weit ist Berlin von Hamburg?", "???"]
        ohne = Zustand(frage="x", zeit=T0)                       # ohne Gesprächs-ID: nichts laden
        gespraechsstand.laden(ohne, db, MC)
        assert not ohne.letzte_turns


def test_speichern_und_letzter_wert():
    with Datenbank(":memory:") as db:
        z = Zustand(frage="Wie viele Minuten sind 3 Stunden?", gespraech="g", zeit=T0,
                    analyse=Analyse(thema="Zeit", typ="berechnung", tools=["execute_python"]),
                    werkzeuge=[WerkzeugErgebnis("execute_python", text="Ergebnis: 180 Minuten", wert=180,
                                                einheit="minutes")])
        gespraechsstand.speichern(z, db)
        assert db.anzahl() == 0                                  # keine Antwort → nichts gespeichert
        z.antwort = "Das sind 180 Minuten."
        gespraechsstand.speichern(z, db)
        t = db.letzte_turns("g", T0, 3, 60)[0]
        assert t.letzter_wert == "180 Minuten" and t.tools == ["execute_python"] and t.typ == "berechnung"
    lang = WerkzeugErgebnis("convert_unit", text="Ergebnis: " + "x" * 80, wert=2.5, einheit="km")
    assert gespraechsstand.letzter_wert([lang, WerkzeugErgebnis("weather", text="Regen")]) == "2,5 km"
    assert gespraechsstand.letzter_wert([WerkzeugErgebnis("weather", text="Regen")]) == ""


def test_kontext_mit_verlauf():
    z = Zustand(frage="Und morgen?", zeit=T0, analyse=Analyse(typ="faktenfrage", gesucht="Wetter morgen"),
                letzte_turns=[_turn(-12, "Wie wird das Wetter heute?", "Heute bleibt es trocken bei 4 Grad.",
                                    thema="Wetter")],
                vorherige_fragen=["Wie wird das Wetter heute?"])
    z.gespraechsstand.thema = "Wetter"
    t = kontext.bauen(z)
    assert "#### Bisheriges Gespräch (Hintergrund, keine geprüfte Quelle)" in t
    assert "Frage (vor 12 Min.): Wie wird das Wetter heute?\nKassandra: Heute bleibt es trocken" in t
    assert "Vorherige Fragen" not in t                           # steht schon im Verlauf
    assert "keine geprüfte Quelle" in t and "Die aktuelle Frage meint: Wetter morgen" in t


def test_verlauf_budget():
    z = Zustand(frage="?", zeit=T0, letzte_turns=[
        _turn(-30, "alt", "a" * 300), _turn(-20, "mittel", "b" * 300), _turn(-10, "neu", "c" * 300)])
    v = kontext.verlauf(z, 700)
    assert "neu" in v and "mittel" in v and "alt" not in v
    nur = kontext.verlauf(z, 100)                                # der jüngste kommt immer, notfalls gekürzt
    assert nur.startswith("Frage (vor 10 Min.): neu") and nur.endswith("…") and len(nur) <= 100


def test_config_memory(config_datei):
    from conftest import GUELTIG
    k = config.lade(config_datei(GUELTIG + '\n[memory]\nturns = 5\ndatei = "x/m.db"\n'))
    assert k.memory.turns == 5 and k.memory_datei == k.datenordner / "x" / "m.db"
    try:
        config.lade(config_datei(GUELTIG + "\n[memory]\nturns = 50\n"))
        assert False
    except config.ConfigFehler as e:
        assert any("[memory] turns" in f for f in e.fehler)


def test_befehl_frage_mit_gespraech(ordner, config_datei):
    _dienste_im_hintergrund(ordner)
    datei = config_datei()
    umgebung = {**os.environ, "XDG_DATA_HOME": str(ordner / "daten")}

    def frage(*argumente):
        r = subprocess.run([sys.executable, "-m", "kassandra.start", "--config", str(datei), "frage", *argumente],
                           capture_output=True, text=True, cwd=WURZEL, timeout=60, env=umgebung)
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    erste = frage("Wie viele Tage bis Weihnachten?", "--gespraech", "test")
    assert "gedächtnis" not in erste
    zweite = frage("Und bis Silvester?", "--gespraech", "test")
    assert "gedächtnis 1 frühere Turns von „test“" in zweite
    dritte = frage("Und bis Ostern?", "--gespraech", "test", "--vergessen")
    assert "(2 Turns von „test“ vergessen)" in dritte and "gedächtnis" not in dritte
    with Datenbank(ordner / "daten" / "kassandra" / "kassandra.db") as db:
        assert db.anzahl("test") == 1
    frage("Ohne Gedächtnis?")                                    # ohne --gespraech: nichts gespeichert
    with Datenbank(ordner / "daten" / "kassandra" / "kassandra.db") as db:
        assert db.anzahl() == 1


def test_kurzfassung_nur_wenn_turns_aus_dem_fenster_fallen():
    with Datenbank(":memory:") as db:
        db.turn_speichern("g", _turn(-30, "Ich plane 84 km. Wie lange bei 18 km/h?", "Etwa 4 Stunden 40 Minuten. Plane Pausen ein.",
                                     letzter_wert="4 Stunden 40 Minuten"))
        db.turn_speichern("g", _turn(-29, "Frage 1", "Antwort eins ist lang genug für einen ganzen Satz hier. Zweiter Satz."))
        db.turn_speichern("g", _turn(-28, "Frage 2", "Ok."))
        z = Zustand(frage="?", gespraech="g", zeit=T0)
        gespraechsstand.laden(z, db, MC)                         # alle 3 Turns im Fenster
        assert len(z.letzte_turns) == 3 and z.kurzfassung == ""
        assert z.gespraechsstand.letzte_antwort == "Ok."
        db.turn_speichern("g", _turn(-5, "Frage 3", "Drei."))
        z = Zustand(frage="?", gespraech="g", zeit=T0)
        gespraechsstand.laden(z, db, MC)                         # der erste Turn ist herausgefallen
        assert [t.frage for t in z.letzte_turns] == ["Frage 1", "Frage 2", "Frage 3"]
        assert z.kurzfassung == "- Nutzer: Ich plane 84 km. Wie lange bei 18 km/h? → Kassandra: Etwa 4 Stunden 40 Minuten."
        spaet = Zustand(frage="?", gespraech="g", zeit=T0 + timedelta(hours=5))   # Thread nach Stunden fortgesetzt
        gespraechsstand.laden(spaet, db, MC)
        assert not spaet.letzte_turns and spaet.kurzfassung.count("\n") == 3
        alt = Zustand(frage="?", gespraech="g", zeit=T0 + timedelta(days=8))
        gespraechsstand.laden(alt, db, MC)
        assert not alt.kurzfassung


def test_kurzfassung_kern_und_budget():
    from kassandra.memory.kurzfassung import bauen, kern
    assert kern("Canberra. Sie wurde 1913 gegründet. Mehr.") == "Canberra. Sie wurde 1913 gegründet."
    assert kern("Am 15. März 2027 ist es so weit. Danach nicht.") == "Am 15. März 2027 ist es so weit."
    assert kern("x" * 300).endswith("…") and len(kern("x" * 300)) == 200
    from kassandra.zustand import Turn
    turns = [_turn(i, f"Frage {i}", f"Antwort Nummer {i} ist ein ganzer Satz mit etwas Länge.", letzter_wert=f"{i} km")
             for i in range(10)]
    voll = bauen(turns, 5000)
    assert voll.count("\n") == 9 and "(Ergebnis: 3 km)" in voll
    knapp = bauen(turns, 400)
    zeilen = knapp.split("\n")
    assert zeilen[0].startswith("- Nutzer: Frage 0") and zeilen[1] == "- …" and zeilen[-1].startswith("- Nutzer: Frage 9")
    assert len(knapp) <= 400


def test_analyse_hinweis_mit_letzter_antwort():
    from kassandra.pipeline.analyse import hinweis
    z = Zustand(frage="Wie viele Wochen bis dahin?", zeit=T0, vorherige_fragen=["Um welches Datum ging es?"])
    z.gespraechsstand.letzte_antwort = "Am Anfang ging es um den 15. März 2027."
    assert 'letzte Antwort: "Am Anfang ging es um den 15. März 2027."' in hinweis(z)
    assert "letzte Antwort" not in hinweis(z, mit_fragen=False)


def test_kontext_mit_kurzfassung():
    z = Zustand(frage="Wie lang war meine Strecke?", zeit=T0, kurzfassung="- Nutzer: Ich plane 84 km.",
                analyse=Analyse(typ="frage"))
    t = kontext.bauen(z)
    assert "#### Früher im Gespräch (Kurzfassung, keine geprüfte Quelle)\n- Nutzer: Ich plane 84 km." in t
    assert "keine geprüfte Quelle" in t.split("### Regeln")[1]


def test_kern_mit_angebot_am_ende():
    from kassandra.memory.kurzfassung import kern
    a = ("Sehr gern, dann schauen wir uns an, was mit deinem Text passiert. Zuerst zerlege ich ihn. "
         "Dann rechne ich. Wenn du magst, können wir als Nächstes über das Training sprechen.")
    assert kern(a) == ("Sehr gern, dann schauen wir uns an, was mit deinem Text passiert. … "
                       "Wenn du magst, können wir als Nächstes über das Training sprechen.")
    assert kern("Das sind 180 Minuten. Brauchst du noch etwas?") == "Das sind 180 Minuten. … Brauchst du noch etwas?"
    assert kern("Erster Satz ist lang genug hier. Zweiter Satz. Dritter Satz.") == "Erster Satz ist lang genug hier."
    assert kern("Nur ein Satz mit Frage?") == "Nur ein Satz mit Frage?"
