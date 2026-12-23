from datetime import datetime

from kassandra import config, prompts
from kassandra.modell.sprachmodell import Antwort
from kassandra.modell.verbindung import DienstFehler
from kassandra.pipeline import antwort, kontext
from kassandra.zustand import Analyse, Gespraechsstand, WerkzeugErgebnis, Zustand

ZEIT = datetime(2026, 12, 20, 19, 0)


class Stub:
    def __init__(self, antwort=None, fehler=None):
        self.antwort, self.fehler, self.anfrage = antwort, fehler, None

    async def chat(self, nachrichten, **kw):
        self.anfrage = {"nachrichten": nachrichten, **kw}
        if self.fehler:
            raise self.fehler
        return self.antwort


def _z(frage="Wie wird das Wetter morgen?", typ="faktenfrage", werkzeuge=(), **kw):
    return Zustand(frage=frage, zeit=ZEIT, analyse=Analyse(typ=typ, gesucht=kw.pop("gesucht", "")),
                   werkzeuge=list(werkzeuge), **kw)


def test_kontext_mit_wetter_und_regeln():
    z = _z(werkzeuge=[WerkzeugErgebnis("weather", text="Dresden, Vorhersage …")])
    t = kontext.bauen(z)
    assert t.startswith("[Systemzeit: Sonntag, 20. Dezember 2026, 19:00 Uhr")
    assert "#### Wetter (verbindlich)\nDresden, Vorhersage …" in t
    assert prompts.lade("regeln/basis") in t and prompts.lade("regeln/wetter") in t
    assert prompts.lade("regeln/kalender") not in t                    # nur Regeln zu vorhandenen Blöcken
    assert t.rstrip().endswith("### Frage\nWie wird das Wetter morgen?")
    assert "{{" not in t and "<!--" not in t


def test_kontext_anschlussfrage():
    z = _z(frage="Und in Nürnberg?", gesucht="Wetter morgen in Nürnberg", vorherige_fragen=["Wetter morgen in Frankfurt?"],
           gespraechsstand=Gespraechsstand(thema="Wetter"))
    t = kontext.bauen(z)
    assert "#### Gesprächsstand\nVorheriges Thema: Wetter\nVorherige Fragen:" in t
    assert "Die aktuelle Frage meint: Wetter morgen in Nürnberg" in t and prompts.lade("regeln/anschluss") in t


def test_kontext_fehler_und_korrektur():
    alt = WerkzeugErgebnis("astro", text="Fehler: „morgen“ ist kein Datum", fehler="„morgen“ ist kein Datum")
    neu = WerkzeugErgebnis("astro", text="objekt: mond …")
    t = kontext.bauen(_z(werkzeuge=[alt, neu]))
    assert "kein Datum" not in t and prompts.lade("regeln/fehler") not in t and prompts.lade("regeln/ergebnis") in t
    t = kontext.bauen(_z(werkzeuge=[alt]))
    assert "NICHT VERFÜGBAR" in t and prompts.lade("regeln/fehler") in t


def test_kontext_rechnung_abschluss_smalltalk_leer():
    t = kontext.bauen(_z(werkzeuge=[WerkzeugErgebnis("execute_python", text="Ergebnis: 180 Minuten", wert=180)]))
    assert "#### Ergebnis (fest, nicht nachrechnen)" in t and prompts.lade("regeln/rechnung") in t
    assert prompts.lade("regeln/abschluss") in kontext.bauen(_z(frage="Danke!", typ="abschluss"))
    t = kontext.bauen(_z(frage="Ich freue mich aufs Wochenende.", typ="bewertung"))
    assert prompts.lade("regeln/smalltalk") in t and "### Material" not in t and prompts.lade("regeln/basis") not in t
    t = kontext.bauen(_z(frage="Was ist ein Neutronenstern?", typ="beschreibung"))
    assert "### Regeln" not in t and "### Material" not in t


async def test_antwort_mit_denken_und_statischem_systemprompt():
    k = config.Config()
    m = Stub(Antwort(text="Morgen wird es in Dresden mild.", denken="Kurz überlegt.", dauer_s=1.0))
    z = _z()
    await antwort.ausfuehren(z, m, k)
    assert z.antwort == "Morgen wird es in Dresden mild." and z.denken == "Kurz überlegt."
    assert m.anfrage["nachrichten"][0] == {"role": "system", "content": prompts.lade("persona")}
    assert m.anfrage["nachrichten"][1]["content"] == z.kontext
    assert m.anfrage["denken"] == "low" and m.anfrage["temperatur"] == 0.3 and m.anfrage["max_tokens"] == 2048
    await antwort.ausfuehren(_z(typ="berechnung"), m, k)
    assert m.anfrage["denken"] is None
    await antwort.ausfuehren(_z(typ="frage"), m, k)
    assert m.anfrage["denken"] == "medium"


async def test_nachbearbeitung():
    k = config.Config()
    z = _z()
    await antwort.ausfuehren(z, Stub(Antwort(text="Das ist **wichtig** und `**code**` bleibt.")), k)
    assert z.antwort == "Das ist wichtig und `**code**` bleibt." and z.eingriffe[0].regel == "antwort.fett_entfernt"
    z = _z()
    await antwort.ausfuehren(z, Stub(Antwort(text="Erster Satz ist vollständig. Zweiter Satz auch. Und dann bricht es ab mitt",
                                             ende="length")), k)
    assert z.antwort == "Erster Satz ist vollständig. Zweiter Satz auch."
    assert z.eingriffe[0].regel == "antwort.abgeschnitten_gekuerzt"


async def test_antwort_fehler():
    k = config.Config()
    z = _z()
    await antwort.ausfuehren(z, Stub(Antwort(text="", ende="length")), k)
    assert "leere Antwort" in z.fehler[0] and [e.regel for e in z.eingriffe] == ["antwort.ohne_denken"]
    z = _z()
    await antwort.ausfuehren(z, Stub(fehler=DienstFehler("Sprachmodell", "Zeitlimit")), k)
    assert z.fehler == ["antwort: Zeitlimit"] and z.antwort == ""


async def test_denken_verbraucht_alles_dann_ohne():
    class Zwei:
        def __init__(self):
            self.denken = []

        async def chat(self, nachrichten, **kw):
            self.denken.append(kw["denken"])
            return (Antwort(text="", denken="Hmm, aber " * 50, ende="length", dauer_s=40, tokens_antwort=2048) if kw["denken"]
                    else Antwort(text="Ab dem 9. März.", dauer_s=3, tokens_antwort=9))
    z, m = _z(), Zwei()
    await antwort.ausfuehren(z, m, config.Config())
    assert z.antwort == "Ab dem 9. März." and not z.fehler and m.denken[1] is None and len(m.denken) == 2
    assert z.schritte[-1].dauer_ms == 43000 and z.denken.startswith("Hmm")
