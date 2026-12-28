"""Lage und Wochenmail: Termine im Bezug zur Schicht, auffälliges Wetter, Versand nur, wenn etwas ansteht."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from kassandra import config, zitate
from kassandra import dienst as dienst_modul
from kassandra.mail import senden
from kassandra.modell.sprachmodell import Antwort
from kassandra.modell.verbindung import DienstFehler
from kassandra.pipeline import lage, wochenmail

SONNTAG = datetime(2027, 2, 7, 17, 0)
MONTAG = date(2027, 2, 8)


def termin(titel, tag, von=None, bis=None, notiz="", ort=""):
    uid = f"{titel}{tag}{von}"
    if von is None:
        zeit = f"DTSTART;VALUE=DATE:{tag:%Y%m%d}\r\nDTEND;VALUE=DATE:{tag + timedelta(days=1):%Y%m%d}\r\n"
    else:
        zeit = f"DTSTART:{tag:%Y%m%d}T{von}00\r\nDTEND:{tag:%Y%m%d}T{bis}00\r\n"
    return f"BEGIN:VEVENT\r\nUID:{uid}\r\nSUMMARY:{titel}\r\n{zeit}DESCRIPTION:{notiz}\r\nLOCATION:{ort}\r\nEND:VEVENT\r\n"


def frueh(tag):
    return termin("Frühschicht", tag, "0600", "1435")


@pytest.fixture
def k(tmp_path):
    k = config.Config()
    k.dienst.datenordner = str(tmp_path / "daten")
    (tmp_path / "kal").mkdir()
    k.werkzeuge.kalender = str(tmp_path / "kal")
    k.wochenmail.aktiv, k.wochenmail.an = True, "ich@example.de"

    def eintragen(*termine):
        (tmp_path / "kal" / "a.ics").write_text("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:t\r\n" + "".join(termine)
                                                + "END:VCALENDAR\r\n", encoding="utf-8", newline="")
    k.eintragen = eintragen
    eintragen()
    return k


def test_plan_mit_bezug_zur_schicht(k):
    do = MONTAG + timedelta(days=3)
    k.eintragen(*(frueh(MONTAG + timedelta(days=i)) for i in range(5)),
                termin("Zahnreinigung", do, "1515", "1600", ort="Praxis Muster"),
                termin("Lieferung", MONTAG, "0900", "1000"), termin("Bäcker", do, "0500", "0520"),
                termin("Brunch", MONTAG + timedelta(days=6), "1100", "1300"))
    zeilen = lage.plan(lage.tage_lesen(k, MONTAG, MONTAG + timedelta(days=6))).split("\n")
    assert zeilen == [
        "- Montag, 8. Februar: Frühschicht 06:00–14:35; Lieferung 09:00–10:00 (ÜBERSCHNEIDET SICH mit der Schicht)",
        "- Dienstag, 9. Februar: Frühschicht 06:00–14:35",
        "- Mittwoch, 10. Februar: Frühschicht 06:00–14:35",
        "- Donnerstag, 11. Februar: Frühschicht 06:00–14:35; Bäcker 05:00–05:20 (endet 40 Minuten vor Schichtbeginn); "
        "Zahnreinigung 15:15–16:00 (40 Minuten nach Schichtende), Ort: Praxis Muster",
        "- Freitag, 12. Februar: Frühschicht 06:00–14:35",
        "- Samstag, 13. Februar: frei (Wochenende)",
        "- Sonntag, 14. Februar: frei (Wochenende); Brunch 11:00–13:00"]


def test_leere_tage_bleiben_an_ihrem_platz(k):
    k.eintragen(frueh(MONTAG + timedelta(days=1)), termin("Chor", MONTAG + timedelta(days=4), "1800", "2000"))
    zeilen = lage.plan(lage.tage_lesen(k, MONTAG, MONTAG + timedelta(days=4))).split("\n")
    assert [z.split(": ", 1)[1] for z in zeilen] == ["nichts eingetragen", "Frühschicht 06:00–14:35", "nichts eingetragen",
                                                     "nichts eingetragen", "Chor 18:00–20:00"]


def _stunden(temp, menge=0.0, code=3, boeen=20.0):
    return [{"zeit": datetime(2027, 2, 7) + timedelta(hours=i), "temp": temp, "menge": menge, "p": 80, "code": code,
             "boeen": boeen} for i in range(72)]


def test_auffaelliges_wetter(k):
    k.eintragen(frueh(MONTAG))
    tag = lage.tage_lesen(k, MONTAG, MONTAG)[0]
    assert lage.auffaellig(tag, _stunden(-0.6, 0.2))[0] == "vor der Frühschicht -1 °C und feucht, Glätte möglich"
    assert lage.auffaellig(tag, _stunden(-3.0))[0] == "vor der Frühschicht -3 °C, Frost"
    assert lage.auffaellig(tag, _stunden(8.0, 1.0))[0] == "vor der Frühschicht wahrscheinlich Regen"
    assert lage.auffaellig(tag, _stunden(10.4)) == []
    assert lage.auffaellig(tag, _stunden(30.4, boeen=71.0, code=95)) == ["Böen bis 71 km/h", "Gewitter möglich", "heiß, bis 30 °C"]


def test_frost_am_freien_tag_ist_keine_nachricht(k):
    k.eintragen(termin("frei", MONTAG), termin("Zahnarzt", MONTAG + timedelta(days=1), "0900", "0930"))
    frei, arzt = lage.tage_lesen(k, MONTAG, MONTAG + timedelta(days=1))
    assert lage.auffaellig(frei, _stunden(-5.0, 0.5)) == []
    assert lage.auffaellig(arzt, _stunden(-5.0, 0.5)) == ["vor Zahnarzt -5 °C und feucht, Glätte möglich"]


def test_nichts_steht_an(k):
    tage = lage.tage_lesen(k, MONTAG, MONTAG + timedelta(days=6))
    assert not lage.steht_an(tage)
    ostern = lage.tage_lesen(k, date(2027, 3, 29), date(2027, 4, 4))
    assert lage.steht_an(ostern) and "Montag, 29. März: frei (Ostermontag)" in lage.plan(ostern)


def test_faellig_einmal_und_nur_sonntags(k):
    assert not wochenmail.faellig(k, SONNTAG - timedelta(minutes=1)) and wochenmail.faellig(k, SONNTAG)
    assert wochenmail.faellig(k, SONNTAG.replace(hour=23)) and not wochenmail.faellig(k, SONNTAG + timedelta(days=1))
    wochenmail.erledigt(k, SONNTAG)
    assert not wochenmail.faellig(k, SONNTAG.replace(hour=18)) and wochenmail.faellig(k, SONNTAG + timedelta(days=7))
    k.wochenmail.aktiv = False
    assert not wochenmail.faellig(k, SONNTAG + timedelta(days=7))


class Modell:
    def __init__(self, text="Nächste Woche hast du Frühschicht."):
        self.text, self.anfragen = text, []

    async def chat(self, nachrichten, **kw):
        self.anfragen.append(nachrichten)
        if self.text is None:
            raise DienstFehler("Sprachmodell", "nicht erreichbar")
        return Antwort(text=self.text, dauer_s=2, tokens_prompt=10, tokens_antwort=5)


async def test_dienst_schreibt_von_sich_aus(k, monkeypatch):
    k.eintragen(frueh(MONTAG))
    raus = []
    monkeypatch.setattr(senden, "senden", lambda m, msg: raus.append(msg))
    monkeypatch.setattr(dienst_modul, "datetime", type("D", (datetime,), {"now": classmethod(lambda c, tz=None: SONNTAG)}))
    k.mail.adresse = "kassandra@example.de"
    d, m = dienst_modul.Dienst(k), Modell()
    await d.wochenmail_pruefen(m, None)
    await d.wochenmail_pruefen(m, None)                                   # zweiter Durchlauf: nichts mehr zu tun
    assert len(raus) == 1 and raus[0]["To"] == "ich@example.de"
    assert raus[0]["Subject"].startswith("Deine Woche ab 8. Februar [k") and "Re:" not in raus[0]["Subject"]
    assert "Frühschicht 06:00–14:35" in m.anfragen[0][1]["content"] and "### Aufgabe" in m.anfragen[0][1]["content"]


async def test_zitat_steht_unveraendert_am_ende(k):
    k.eintragen(frueh(MONTAG))
    k.datenordner.mkdir(parents=True)
    zitate.datei(k).write_text("Alles // hat Zeit. | Anna Beispiel | Heft 1\n", encoding="utf-8")
    m = Modell()
    z = await wochenmail.bauen(k, m, SONNTAG, "ab12")
    assert z.antwort == m.text + "\n\n„Alles\nhat Zeit.“\n– Anna Beispiel, Heft 1"
    assert "hat Zeit" not in str(m.anfragen)                              # das Modell sieht es nie
    assert (await wochenmail.bauen(k, Modell(None), SONNTAG, "ab12")).antwort == ""


async def test_dienst_schweigt_oder_versucht_es_spaeter(k, monkeypatch):
    raus = []
    monkeypatch.setattr(senden, "senden", lambda m, msg: raus.append(msg))
    monkeypatch.setattr(dienst_modul, "datetime", type("D", (datetime,), {"now": classmethod(lambda c, tz=None: SONNTAG)}))
    k.eintragen(frueh(MONTAG))
    d = dienst_modul.Dienst(k)
    await d.wochenmail_pruefen(Modell(None), None)
    assert not raus and wochenmail.faellig(k, SONNTAG)                    # Modell weg: bleibt fällig …
    m = Modell()
    await d.wochenmail_pruefen(m, None)
    assert not m.anfragen                                                 # … aber erst nach einer Pause
    k.eintragen()
    d = dienst_modul.Dienst(k)
    await d.wochenmail_pruefen(m, None)
    assert not raus and not m.anfragen and not wochenmail.faellig(k, SONNTAG)     # nichts steht an: erledigt


# --- Stiller Hintergrund -------------------------------------------------------------------------

def test_heute_und_morgen(k):
    k.eintragen(frueh(MONTAG), termin("Zahnarzt", MONTAG, "1600", "1630"), termin("Urlaub", MONTAG + timedelta(days=1)))
    t = lage.heute_und_morgen(k, datetime(2027, 2, 8, 15, 0))
    assert t == ("heute: Frühschicht 06:00–14:35, schon vorbei; Zahnarzt 16:00–16:30, beginnt in 1 Stunde\n"
                 "morgen: frei (Urlaub)")
    assert "läuft gerade" in lage.heute_und_morgen(k, datetime(2027, 2, 8, 7, 0))
    assert lage.heute_und_morgen(k, datetime(2027, 2, 10, 7, 0)) == ""                 # leere Werktage: kein Wort


async def test_situation_nur_ohne_werkzeug(k, monkeypatch):
    from kassandra import ablauf
    from kassandra.pipeline import kontext
    from kassandra.zustand import Analyse, Zustand

    async def lagebericht(config, jetzt, ort=""):
        return "heute: Frühschicht"
    monkeypatch.setattr(lage, "situation", lagebericht)

    async def durchlauf(typ, tools=(), aus=()):
        async def analysieren(z, *_):
            z.analyse = Analyse(typ=typ, tools=list(tools))

        async def nichts(*_a, **_kw):
            return None

        async def antworten(z, m, c):
            z.kontext = kontext.bauen(z, ohne=c.regeln.aus)
        monkeypatch.setattr(ablauf.analyse, "ausfuehren", analysieren)
        monkeypatch.setattr(ablauf.antwort, "ausfuehren", antworten)
        for stufe in (ablauf.werkzeugstufe, ablauf.nachschlagen, ablauf.woerterbuch, ablauf.grammatik):
            monkeypatch.setattr(stufe, "ausfuehren", nichts)
        k.regeln.aus = list(aus)
        return await ablauf.beantworten(Zustand(frage="Bin müde.", zeit=SONNTAG), None, k)
    z = await durchlauf("bewertung")
    assert "Situation des Nutzers" in z.kontext and z.regeln == ["basis", "situation", "smalltalk"]
    assert not (await durchlauf("faktenfrage")).situation
    assert not (await durchlauf("frage", ["calendar_get"])).situation
    assert "Situation" not in (await durchlauf("bewertung", aus=["situation"])).kontext


async def test_keine_entwarnung_beim_wetter(k, monkeypatch):
    morgen = date.today() + timedelta(days=1)

    async def stunden(ort, von, bis):
        start = datetime.combine(von, datetime.min.time())
        return "Musterstadt", [{"zeit": start + timedelta(hours=i), "temp": -3.0 + i % 12, "menge": 0.5, "p": 90, "code": 61,
                                "boeen": 10.0} for i in range(24 * ((bis - von).days + 1))]
    monkeypatch.setattr(lage.wx, "stunden", stunden)
    assert await lage.wetter(k, lage.tage_lesen(k, morgen, morgen)) == ("Wetter in Musterstadt: -3 bis 8 °C", {})


async def test_warnung_steht_beim_tag(k, monkeypatch):
    morgen = date.today() + timedelta(days=1)

    async def stunden(ort, von, bis):
        start = datetime.combine(von, datetime.min.time())
        return "Musterstadt", [{"zeit": start + timedelta(hours=i), "temp": 9.0, "menge": 0.0, "p": 0, "code": 3, "boeen": 70.0}
                               for i in range(24 * ((bis - von).days + 1))]
    monkeypatch.setattr(lage.wx, "stunden", stunden)
    k.eintragen(termin("Urlaub", morgen))
    _, text = await lage.lesen(k, morgen, morgen)
    assert text == f"- {lage.tagtext(morgen)}: frei (Urlaub); Böen bis 70 km/h\nWetter in Musterstadt: 9 bis 9 °C"


def test_anleitung_ohne_beispielsaetze():
    """Beispielsätze landeten wörtlich in der Mail, auch wenn sie nicht zutrafen."""
    from kassandra import prompts
    text = prompts.roh("wochenmail")
    assert "„" not in text and "glatt" not in text.lower() and "glätte" not in text.lower()
