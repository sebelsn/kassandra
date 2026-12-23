"""Zeitangaben in Worten (_zeitbezug), Stichworte für frei/Dienst und die Einteilung der Tage im Kalender."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest

from kassandra import config
from kassandra import werkzeuge as w
from kassandra.pipeline import kontext
from kassandra.werkzeuge import WerkzeugFehler, _stichworte
from kassandra.werkzeuge._zeitbezug import lesen
from kassandra.zustand import WerkzeugErgebnis, Zustand

DI = date(2026, 12, 22)                    # Dienstag, KW 52


def d(t, m, j=2026):
    return date(j, m, t)


@pytest.mark.parametrize("text, von, bis", [
    ("heute", d(22, 12), d(22, 12)), ("Morgen", d(23, 12), d(23, 12)), ("übermorgen", d(24, 12), d(24, 12)),
    ("uebermorgen", d(24, 12), d(24, 12)), ("gestern", d(21, 12), d(21, 12)), ("morgen früh", d(23, 12), d(23, 12)),
    ("heute Abend", d(22, 12), d(22, 12)), ("heute Morgen", d(22, 12), d(22, 12)),
    ("am Freitag", d(25, 12), d(25, 12)), ("Dienstag", d(22, 12), d(22, 12)), ("nächsten Dienstag", d(29, 12), d(29, 12)),
    ("nächsten Freitag", d(25, 12), d(25, 12)), ("letzten Dienstag", d(15, 12), d(15, 12)),
    ("letzten Montag", d(21, 12), d(21, 12)), ("Freitagabend", d(25, 12), d(25, 12)),
    ("Freitag nächste Woche", d(1, 1, 2027), d(1, 1, 2027)), ("nächste Woche Montag", d(28, 12), d(28, 12)),
    ("diese Woche", d(22, 12), d(27, 12)), ("nächste Woche", d(28, 12), d(3, 1, 2027)),
    ("naechste_woche", d(28, 12), d(3, 1, 2027)), ("in der nächsten Woche", d(28, 12), d(3, 1, 2027)),
    ("kommende Woche", d(28, 12), d(3, 1, 2027)), ("übernächste Woche", d(4, 1, 2027), d(10, 1, 2027)),
    ("letzte Woche", d(14, 12), d(20, 12)), ("in 2 Wochen", d(4, 1, 2027), d(10, 1, 2027)),
    ("in drei Tagen", d(25, 12), d(25, 12)), ("die nächsten 14 Tage", d(22, 12), d(4, 1, 2027)),
    ("nächste zwei Wochen", d(22, 12), d(4, 1, 2027)),
    ("Wochenende", d(26, 12), d(27, 12)), ("am Wochenende", d(26, 12), d(27, 12)),
    ("kommendes Wochenende", d(26, 12), d(27, 12)), ("nächstes Wochenende", d(2, 1, 2027), d(3, 1, 2027)),
    ("letztes Wochenende", d(19, 12), d(20, 12)),
    ("KW 44", d(26, 10), d(1, 11)), ("KW 2", d(11, 1, 2027), d(17, 1, 2027)), ("kw 10 2027", d(8, 3, 2027), d(14, 3, 2027)),
    ("KW 44 (2027)", d(1, 11, 2027), d(7, 11, 2027)), ("Kalenderwoche 53", d(28, 12), d(3, 1, 2027)),
    ("im Februar", d(1, 2, 2027), d(28, 2, 2027)), ("Februar 2028", d(1, 2, 2028), d(29, 2, 2028)),
    ("November", d(1, 11), d(30, 11)), ("Oktober", d(1, 10), d(31, 10)), ("September", d(1, 9, 2027), d(30, 9, 2027)), ("Dezember", d(1, 12), d(31, 12)),
    ("Anfang Februar", d(1, 2, 2027), d(10, 2, 2027)), ("Ende Februar 2027", d(21, 2, 2027), d(28, 2, 2027)),
    ("nächsten Monat", d(1, 1, 2027), d(31, 1, 2027)), ("diesen Monat", d(1, 12), d(31, 12)), ("2027-02", d(1, 2, 2027), d(28, 2, 2027)),
    ("2027", d(1, 1, 2027), d(31, 12, 2027)), ("nächstes Jahr", d(1, 1, 2027), d(31, 12, 2027)),
    ("im Jahr 2027", d(1, 1, 2027), d(31, 12, 2027)),
    ("2026-12-24", d(24, 12), d(24, 12)), ("24.12.", d(24, 12), d(24, 12)), ("am 3.1.", d(3, 1, 2027), d(3, 1, 2027)),
    ("24. Dezember", d(24, 12), d(24, 12)), ("Donnerstag, 24. Dezember 2026", d(24, 12), d(24, 12)),
    ("20. Mai 2027", d(20, 5, 2027), d(20, 5, 2027)), ("29.2.2028", d(29, 2, 2028), d(29, 2, 2028)), ("29.2.", None, None),
    ("1.2. bis 14.2.", d(1, 2, 2027), d(14, 2, 2027)), ("vom 1. bis 14. Februar 2027", d(1, 2, 2027), d(14, 2, 2027)),
    ("28.12. bis 3.1.", d(28, 12), d(3, 1, 2027)), ("28.12. bis 3.1.2027", d(28, 12), d(3, 1, 2027)),
    ("2026-12-24 bis 2026-12-26", d(24, 12), d(26, 12)), ("2026-12-24/2026-12-26", d(24, 12), d(26, 12)),
    ("24.12.-26.12.", d(24, 12), d(26, 12)), ("morgen bis Sonntag", d(23, 12), d(27, 12)),
    ("Februar bis April 2027", d(1, 2, 2027), d(30, 4, 2027)),
    ("Ostermontag", d(29, 3, 2027), d(29, 3, 2027)), ("an Ostermontag 2028", d(17, 4, 2028), d(17, 4, 2028)),
    ("Ostern", d(26, 3, 2027), d(29, 3, 2027)), ("über Weihnachten", d(24, 12), d(26, 12)),
    ("Pfingsten 2027", d(16, 5, 2027), d(17, 5, 2027)), ("Heiligabend bis Neujahr", d(24, 12), d(1, 1, 2027)),
    ("Woche nach Ostern 2027", d(29, 3, 2027), d(4, 4, 2027)), ("die ganze Woche nach Weihnachten", d(28, 12), d(3, 1, 2027)),
    ("Osterwoche 2027", d(29, 3, 2027), d(4, 4, 2027)), ("nach Ostern 2027", d(29, 3, 2027), d(4, 4, 2027)),
    ("Karwoche 2027", d(22, 3, 2027), d(28, 3, 2027)), ("Pfingstwoche", d(17, 5, 2027), d(23, 5, 2027)),
    ("in der Woche nach Pfingsten", d(17, 5, 2027), d(23, 5, 2027)),
    ("3. oder 10. Februar", d(3, 2, 2027), d(10, 2, 2027)), ("3.2. und 10.2.", d(3, 2, 2027), d(10, 2, 2027)),
    ("am 3. Februar oder am 10. Februar", d(3, 2, 2027), d(10, 2, 2027)), ("Samstag und Sonntag", d(26, 12), d(27, 12)),
    ("zwischen dem 28.12. und dem 3.1.", d(28, 12), d(3, 1, 2027)),
    ("irgendwann", None, None), ("nach Weihnachten irgendwann", None, None), ("KW 54", None, None), ("31.2.2027", None, None),
    ("14.2.2027 bis 1.2.2027", None, None)])
def test_lesen(text, von, bis):
    if von is None:
        with pytest.raises(WerkzeugFehler):
            lesen(text, DI)
    else:
        assert lesen(text, DI) == (von, bis)


def test_wochenende_am_wochenende():
    sa, so = d(26, 12), d(27, 12)
    assert lesen("Wochenende", sa) == (sa, so) and lesen("dieses Wochenende", so) == (so, so)
    assert lesen("nächstes Wochenende", so) == (d(2, 1, 2027), d(3, 1, 2027)) == lesen("kommendes Wochenende", so)


def test_montag_bis_freitag():
    assert lesen("Montag bis Freitag", d(27, 12)) == (d(28, 12), d(1, 1, 2027))      # vom Sonntag aus: die nächsten
    assert lesen("Montag bis Freitag", DI) == (d(28, 12), d(1, 1, 2027))             # Montag ist vorbei: nächste Woche


# --- Stichworte -------------------------------------------------------------------------------

def test_stichworte_ganze_woerter_und_stern():
    p = _stichworte.passt
    assert p(["frei"], "Frei") and not p(["frei"], "Karfreitag") and not p(["frei"], "Freitag")
    assert p(["*schicht"], "Frühschicht: 06:00–14:35") and not p(["*schicht"], "Schichtleiter")
    assert p(["Schulung*"], "Schulungstage") and p(["gesetzlicher Feiertag"], "gesetzlicher  Feiertag in Land Brandenburg")
    a = lambda titel, notiz="": _stichworte.art({"titel": titel, "details": notiz}, _stichworte.STANDARD)
    assert a("Karfreitag", "gesetzlicher Feiertag in Land Brandenburg") == "frei" and a("Karfreitag") == ""
    assert a("frei", "Überstunden abbummeln") == "frei" and a("Schulungstage") == "dienst" and a("Siegerehrung") == ""


def test_stichwortdatei(tmp_path):
    vorlage = Path(__file__).parent.parent / "kalender-stichworte.beispiel.txt"
    assert _stichworte.zerlegen(vorlage.read_text(encoding="utf-8")) == (_stichworte.STANDARD, [])      # Vorlage = Standard
    k = config.Config(datei=tmp_path / "kassandra.toml")
    assert _stichworte.laden(k) == _stichworte.STANDARD                               # ohne Datei: Standard
    datei = tmp_path / _stichworte.DATEI
    datei.write_text("[frei]\nBrückentag  # Kommentar\n[dienst]\n*dienst\n", encoding="utf-8")
    assert _stichworte.laden(k) == {"frei": ["Brückentag"], "dienst": ["*dienst"],
                                    **{a: _stichworte.STANDARD[a] for a in ("immer frei", "abbummeln", "nachholtag")}}   # ältere Datei
    datei.write_text("[immer frei]\nMontag\n", encoding="utf-8")
    assert _stichworte.laden(k)["immer frei"] == ["Montag"]
    datei.write_text("[immer frei]\nBlaumontag\n", encoding="utf-8")
    assert len(_stichworte.zerlegen(datei.read_text(encoding="utf-8"))[1]) == 1
    datei.write_text("Urlaub\n[freii]\nX\n[dienst]\n*\n", encoding="utf-8")
    assert len(_stichworte.zerlegen(datei.read_text(encoding="utf-8"))[1]) == 4


# --- Einteilung der Tage ------------------------------------------------------------------------

def _termin(uid, titel, tag, notiz="", stunden=None):
    zeit = (f"DTSTART:{tag:%Y%m%d}T{stunden[0]:02d}0000\r\nDTEND:{tag:%Y%m%d}T{stunden[1]:02d}0000" if stunden
            else f"DTSTART;VALUE=DATE:{tag:%Y%m%d}")
    return (f"BEGIN:VEVENT\r\nUID:{uid}\r\nSUMMARY:{titel}\r\n{zeit}\r\n"
            + (f"DESCRIPTION:{notiz}\r\n" if notiz else "") + "END:VEVENT\r\n")


@pytest.fixture
def kal(tmp_path):
    f = "gesetzlicher Feiertag in Land Brandenburg"
    termine = [_termin("1", "Karfreitag", d(26, 3, 2027), f), _termin("2", "Karfreitag", d(26, 3, 2027), f),
               _termin("3", "Ostermontag", d(29, 3, 2027), f), _termin("4", "Spätschicht", d(30, 3, 2027), "", (14, 23)),
               _termin("5", "Himmelfahrt", d(6, 5, 2027), f), _termin("6", "Frühschicht", d(6, 5, 2027), "", (6, 14)),
               _termin("7", "frei", d(4, 1, 2027), "Überstunden abbummeln"), _termin("8", "Siegerehrung", d(5, 1, 2027))]
    (tmp_path / "a.ics").write_text("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:t\r\n" + "".join(termine) + "END:VCALENDAR\r\n",
                                    encoding="utf-8")
    k = config.Config()
    k.werkzeuge.kalender = str(tmp_path)
    return w.Kontext(jetzt=datetime(2026, 12, 22, 15, 0), config=k)


async def test_einteilung(kal):
    async def fragen(**a):
        r = await w.ausfuehren("calendar_get", a, kal)
        assert r.ok, r.fehler
        return r.text
    t = await fragen(zeitraum="Ostermontag", suche=None)
    assert "- FREI: Montag, 29. März (Ostermontag)" in t and "Montag, 29.03.2027" in t
    assert await fragen(suche="Ostermontag") == t                                     # als Suchwort dasselbe
    t = await fragen(zeitraum="Ostern")
    assert "GENAU 2 Termin(e)" in t                                                   # doppelter Karfreitag zählt einmal
    assert "Sonntag, 28. März (Ostersonntag)" in t and "- FREI (Wochenende): Samstag, 27. März" in t   # ohne Eintrag
    t = await fragen(zeitraum="6.5.2027")
    assert "- DIENST: Donnerstag, 6. Mai" in t and "- FREI" not in t                  # Dienst geht vor Feiertag
    t = await fragen(zeitraum="5.1.2027")
    assert "weder Dienst noch frei eingetragen: Dienstag, 5. Januar" in t
    t = await fragen(zeitraum="2027", suche="gesetzlicher Feiertag")                  # sucht auch in der Notiz
    assert "GENAU 3 Termin(e)" in t and "Einteilung" not in t
    assert "GENAU 1 Termin" in await fragen(zeitraum="2027", suche="Christi Himmelfahrt")
    t = await fragen(zeitraum="2027", suche="frei")
    assert "GENAU 4 Termin(e)" in t and "Spätschicht" not in t
    t = await fragen(suche="frei")                                                    # „Wann habe ich wieder frei?“
    assert "nächster freier Tag ab morgen: Freitag, 25. Dezember 2026 (1. Weihnachtstag)" in t
    assert "NICHTS EINGETRAGEN (weder Dienst noch frei): Dienstag bis Donnerstag (22.–24. Dezember)" in t
    t = await fragen(zeitraum="nächste Woche", suche="frei")                          # so übergab es das Modell
    assert "nächster freier Tag ab morgen: Freitag, 25. Dezember 2026" in t
    t = await fragen(zeitraum="24.12.", suche="frei")
    assert "NICHTS EINGETRAGEN" in t and "nicht dass der Tag frei ist" in t
    t = await fragen(zeitraum="2.1.2027")                                             # leerer Samstag
    assert "- FREI (Wochenende): Samstag, 2. Januar" in t and "nicht dass der Tag frei" not in t
    t = await fragen(zeitraum="nächste Woche", suche="Spätschicht")                   # gemeint war „meine nächste“
    assert "Unabhängig vom Zeitraum" in t and "der nächste ist in 98 Tagen" in t
    assert "der nächste ist in 98 Tagen" in await fragen(suche="Spät")                # weiter als 90 Tage voraus


def test_fehler_steht_nicht_unter_verbindlich():
    z = Zustand(frage="Muss ich an Ostermontag arbeiten?")
    z.werkzeuge = [WerkzeugErgebnis("calendar_get", text="Fehler: kaputt", fehler="kaputt")]
    t = kontext.bauen(z)
    assert "#### Kalender: NICHT VERFÜGBAR" in t and "Es liegen keine Daten vor" in t
    assert "verbindlich)" not in t.split("### Regeln")[0].split("### Material")[1] and "allgemeinen Vermutung" in t
