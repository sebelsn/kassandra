"""Zeitkonto: Kontostand + Schichten aus dem Kalender. Alle Erwartungen von Hand gerechnet (Soll 7 h, netto 8 h 05)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from kassandra import config
from kassandra import werkzeuge as w
from kassandra.werkzeuge import _stichworte
from kassandra.werkzeuge import zeitkonto as z

NOTIZ = "Frühschicht: 06:00–14:35 | Pause: 11:00–11:30 (unbezahlt) | Netto: 8h05"


def schicht(tag: date, titel="Frühschicht", notiz=NOTIZ) -> str:
    return (f"BEGIN:VEVENT\r\nUID:s{tag}{titel}\r\nSUMMARY:{titel}\r\nDTSTART:{tag:%Y%m%d}T060000\r\n"
            f"DTEND:{tag:%Y%m%d}T143500\r\nDESCRIPTION:{notiz}\r\nEND:VEVENT\r\n")


def frei(tag: date, titel="frei", notiz="Überstunden abbummeln") -> str:
    return (f"BEGIN:VEVENT\r\nUID:f{tag}\r\nSUMMARY:{titel}\r\nDTSTART;VALUE=DATE:{tag:%Y%m%d}\r\n"
            f"DTEND;VALUE=DATE:{tag + timedelta(days=1):%Y%m%d}\r\nDESCRIPTION:{notiz}\r\nEND:VEVENT\r\n")


def werktage(von: date, n: int) -> list[date]:
    return [d for d in (von + timedelta(days=i) for i in range(n * 2 + 7)) if d.weekday() < 5][:n]


@pytest.fixture
def fragen(tmp_path):
    async def _fragen(eintraege, stand="Stand: 0:00 am 31.01.2027", jetzt=datetime(2027, 2, 1, 5, 0), **args):
        ordner = tmp_path / "kal"
        ordner.mkdir(exist_ok=True)
        (ordner / "a.ics").write_text("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:t\r\n" + "".join(eintraege)
                                      + "END:VCALENDAR\r\n", encoding="utf-8", newline="")
        if stand is not None:
            (tmp_path / z.DATEI).write_text(f"Wochenstunden: 35\nArbeitstage: 5\n{stand}\n", encoding="utf-8")
        k = config.Config(datei=tmp_path / "kassandra.toml")
        k.werkzeuge.kalender = str(ordner)
        return await w.ausfuehren("zeitkonto", args, w.Kontext(jetzt=jetzt, config=k))
    return _fragen


@pytest.mark.parametrize("text, minuten", [("12:30", 750), ("8h05", 485), ("12 h 30", 750), ("12,5", 750), ("-3:15", -195),
                                           ("35", 2100), ("7 h", 420), ("1:75", None), ("viel", None), ("", None)])
def test_minuten_lesen(text, minuten):
    assert z.minuten_lesen(text) == minuten


def test_datei_lesen():
    vorlage = Path(__file__).parent.parent / "zeitkonto.beispiel.txt"
    a, meldungen = z.zerlegen(vorlage.read_text(encoding="utf-8"))
    assert (a.wochenstunden, a.soll, a.stand, meldungen) == (2100, 420, None, [])
    a, meldungen = z.zerlegen("Stand: -3:15 am 22.12.2026   # Abrechnung\nUrlaub: 30\nWochenstunden: viel\nStand: 5 am 31.2.2027")
    assert (a.stand, a.stand_am, a.wochenstunden, len(meldungen)) == (-195, date(2026, 12, 22), None, 3)


async def test_sieben_arbeitstage_fuer_einen_freien_tag(fragen):
    schichten = [schicht(d) for d in werktage(date(2027, 2, 1), 20)]
    t = (await fragen(schichten)).text                              # 7 × 1:05 = 7:35, 13 × 1:05 = 14:05
    assert "nach der Schicht am Dienstag, 9. Februar 2027" in t and "noch 7 Arbeitstage" in t and "7 Stunden 35 Minuten auf" in t
    assert "Bei null angefangen" not in t                         # nur ohne Kontostand
    t = (await fragen(schichten, tage_frei=2)).text
    assert "Mittwoch, 17. Februar 2027" in t and "noch 13 Arbeitstage" in t
    t = (await fragen(schichten, tage_frei=4)).text                 # 20 × 1:05 = 21:40, es fehlen 6:20 = 6 Tage
    assert "Es fehlen 6 Stunden 20 Minuten, das sind 6 weitere Arbeitstage" in t


async def test_samstag_zaehlt_ganz_nachholtag_wie_arbeitstag(fragen):
    samstag = date(2027, 2, 6)
    t = (await fragen([schicht(samstag)], zeitpunkt="7.2.2027")).text
    assert "am Sonntag, 7. Februar 2027: 8 Stunden 5 Minuten" in t
    t = (await fragen([schicht(samstag, notiz="Nachholtag für Himmelfahrt | " + NOTIZ)], zeitpunkt="7.2.2027")).text
    assert "am Sonntag, 7. Februar 2027: 1 Stunde 5 Minuten" in t
    bruecke = frei(date(2027, 5, 7), "frei", "Brückentag, wird nachgeholt am 22.5.")
    samstag = schicht(date(2027, 5, 22), notiz="Nachholtag | " + NOTIZ)
    t = (await fragen([bruecke, samstag], zeitpunkt="23.5.2027")).text
    assert "am Sonntag, 23. Mai 2027: 1 Stunde 5 Minuten" in t


async def test_abbummeln_kostet_urlaub_und_feiertag_nicht(fragen):
    t = (await fragen([frei(date(2027, 2, 2)), frei(date(2027, 2, 3), "Urlaub", ""), frei(date(2027, 2, 6))],
                      stand="Stand: 10:00 am 31.01.2027", zeitpunkt="7.2.2027")).text
    assert "am Sonntag, 7. Februar 2027: 3 Stunden," in t           # nur der 2.2.; der Samstag ist ohnehin frei
    t = (await fragen([frei(date(2027, 2, 2))], stand="Stand: 10:00 am 31.01.2027")).text      # schon verplant
    assert "hier abgezogen: 1 Tag = 7 Stunden, Dienstag, 2. Februar" in t and "reicht das Konto nicht ganz" not in t and "Es fehlen 4 Stunden." in t


async def test_schicht_von_heute_zaehlt_erst_nach_feierabend(fragen):
    s = [schicht(date(2027, 2, 1))]
    assert "Zeitkonto heute: 0 Stunden." in (await fragen(s)).text
    assert "Zeitkonto heute: 1 Stunde 5 Minuten (gerechnet ab" in (await fragen(s, jetzt=datetime(2027, 2, 1, 16, 0))).text
    r = await fragen(s, stand="Stand: 20:00 am 01.02.2027")          # Stand von heute: nicht doppelt zählen
    assert "Zeitkonto heute: 20 Stunden." in r.text and "reicht schon jetzt" in r.text


async def test_hinweise(fragen):
    t = (await fragen([schicht(date(2027, 2, 1)), frei(date(2027, 2, 1)), schicht(date(2027, 2, 10))], zeitpunkt="10.2.2027")).text
    assert "gezählt als Arbeit: 1.2.2027" in t and "an 6 Werktagen nichts" in t


async def test_ohne_stand_und_ohne_datei(fragen):
    s = [schicht(d) for d in werktage(date(2027, 2, 1), 5)]
    r = await fragen(s, stand="Stand:")
    assert r.ok and "nicht hinterlegt" in r.text and "Bei null angefangen sind das 7 Arbeitstage für 1 freien Tag" in r.text


async def test_ohne_wochenstunden(fragen):
    r = await fragen([], stand=None)
    assert not r.ok and "zeitkonto.txt" in r.fehler


def test_netto_ohne_notiz():
    t = {"details": "", "ganztags": False, "beginn": datetime(2027, 2, 1, 6), "ende": datetime(2027, 2, 1, 14, 35)}
    assert z.netto(t) == 485
    assert _stichworte.art({"titel": "Bummeltag", "details": ""}, _stichworte.STANDARD) == "frei"


async def test_stand_in_der_frage_geht_vor(fragen):
    s = [schicht(d) for d in werktage(date(2027, 2, 1), 5)]
    r = await fragen(s, stand="Stand:", **{"tage_frei": 1})
    assert "in seiner Frage nennen" in r.text


async def test_genannter_stand(tmp_path):
    from kassandra.werkzeuge import Kontext
    (tmp_path / z.DATEI).write_text("Wochenstunden: 35\nStand: 1:00 am 31.01.2027\n", encoding="utf-8")
    (tmp_path / "kal").mkdir()
    k = config.Config(datei=tmp_path / "kassandra.toml")
    k.werkzeuge.kalender = str(tmp_path / "kal")
    c = Kontext(jetzt=datetime(2027, 2, 1, 5), config=k)
    r = await w.ausfuehren("zeitkonto", {"stand": "18:45"}, c)
    assert "Zeitkonto heute: 18 Stunden 45 Minuten." in r.text and "bleiben 11 Stunden 45 Minuten" in r.text
    assert not (await w.ausfuehren("zeitkonto", {"stand": "viel"}, c)).ok


async def test_kalender_nennt_weitere_treffer(tmp_path):
    ev = [frei(date(2027, 2, 1) + timedelta(days=i)) for i in range(8)]
    (tmp_path / "a.ics").write_text("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:t\r\n" + "".join(ev) + "END:VCALENDAR\r\n",
                                    encoding="utf-8", newline="")
    k = config.Config()
    k.werkzeuge.kalender = str(tmp_path)
    r = await w.ausfuehren("calendar_get", {"suche": "abbummeln"}, w.Kontext(jetzt=datetime(2027, 1, 20), config=k))
    assert "noch 5 weitere im Kalender, zuletzt am 08.02.2027" in r.text


async def test_unlesbarer_stand_wird_gemeldet(fragen):
    r = await fragen([], stand="Stand: 12:30 am 22.12.2026      (im Minus: +50 am 22.12.2026)")
    assert "Hinweis: In zeitkonto.txt ist eine Zeile nicht lesbar. Zeile 3" in r.text
    assert z.zerlegen("Stand: 100:00 am 22.12.2026")[0].stand == 6000


async def test_abbummeln_ueber_dem_guthaben_und_andere_dauer(fragen):
    ev = [frei(d) for d in werktage(date(2027, 2, 2), 3)]
    t = (await fragen(ev, stand="Stand: 20:00 am 31.01.2027")).text
    assert "3 Tage = 21 Stunden, Dienstag bis Donnerstag (2.–4. Februar)" in t
    assert "am Donnerstag, 4. Februar 2027 steht es bei minus 1 Stunde." in t
    kurz = {"titel": "Schulung", "details": "", "ort": "", "ganztags": False, "letzter_tag": None,
            "beginn": datetime(2027, 2, 1, 8), "ende": datetime(2027, 2, 1, 14, 30)}
    lang = [{**kurz, "titel": "Frühschicht", "details": NOTIZ, "beginn": datetime(2027, 2, i, 6), "ende": datetime(2027, 2, i, 14, 35)}
            for i in (2, 3)]
    p = z.planen([kurz, *lang], date(2027, 2, 1), date(2027, 2, 3), _stichworte.STANDARD, 420)
    assert (p.plus, p.anders, p.buchung[date(2027, 2, 1)]) == (65, {date(2027, 2, 1): ("Schulung", 360)}, -60)


async def test_bestimmter_zeitraum_frei(fragen):
    # Woche nach Ostern 2027: Ostermontag kostet nichts, bleiben 30.3.–2.4. = 4 Tage = 28 h
    schichten = [schicht(d) for d in werktage(date(2027, 3, 1), 40) if d not in (date(2027, 3, 26), date(2027, 3, 29))]
    args = {"frei_zeitraum": "Woche nach Ostern 2027", "jetzt": datetime(2027, 3, 1, 5)}
    t = (await fragen(schichten, stand="Stand: 15:00 am 28.02.2027", **args)).text        # 19 × 1:05 = 20:35 → 35:35
    assert t.startswith("Ergebnis: JA, das Zeitkonto reicht. Damit ist der ganze Zeitraum durchgehend frei.")
    assert "4 Abbummeltage = 28 Stunden, Dienstag bis Freitag (30. März – 2. April)" in t
    assert "Am Abend vorher stehen 35 Stunden 35 Minuten auf dem Konto. Das reicht, danach bleiben 7 Stunden 35 Minuten." in t
    t = (await fragen(schichten, stand="Stand: 5:00 am 28.02.2027", **args)).text
    assert "Das reicht nicht, es fehlen 2 Stunden 25 Minuten." in t and "Zeitkonto heute" not in t and t.startswith("Ergebnis: NEIN")
    spaeter = [frei(d) for d in werktage(date(2027, 4, 5), 3)]                             # danach noch 21 h eingetragen
    ohne = [s for s in schichten if not any(f"{d:%Y%m%d}T06" in s for d in werktage(date(2027, 4, 5), 3))]
    t = (await fragen(ohne + spaeter, stand="Stand: 15:00 am 28.02.2027", **args)).text
    assert "wird es dann aber zu knapp" in t
    t = (await fragen(schichten, stand="Stand: 15:00 am 28.02.2027", zeitpunkt="28.3.2027", jetzt=datetime(2027, 3, 1, 5))).text
    assert "Das reicht für 5 freie Tage zu je 7 Stunden." in t


async def test_zeit_neben_der_schicht(tmp_path):
    spaet = schicht(date(2027, 2, 1), "Spätschicht", "").replace("T060000", "T143000").replace("T143500", "T230500")
    (tmp_path / "a.ics").write_text("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:t\r\n" + spaet + schicht(date(2027, 2, 8))
                                    + "END:VCALENDAR\r\n", encoding="utf-8", newline="")
    k = config.Config()
    k.werkzeuge.kalender = str(tmp_path)
    r = await w.ausfuehren("calendar_get", {"zeitraum": "Februar 2027", "suche": "Zahnarzt"},
                           w.Kontext(jetzt=datetime(2026, 12, 22), config=k))
    assert ("Zeit neben der Schicht: an Tagen mit Spätschicht vormittags bis 14:30; "
            "an Tagen mit Frühschicht nachmittags ab 14:35.") in r.text


@pytest.mark.parametrize("stand", ["Stand: 0:00 am 31.01.2026", ""])
def test_pruefen_mit_eingerichtetem_zeitkonto(tmp_path, capsys, stand):
    from kassandra import pruefen
    tage = werktage(date.today() + timedelta(days=1), 3)
    (tmp_path / "a.ics").write_text("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:t\r\n" + "".join(schicht(t) for t in tage)
                                    + "END:VCALENDAR\r\n", encoding="utf-8", newline="")
    (tmp_path / z.DATEI).write_text(f"Wochenstunden: 35\nArbeitstage: 5\n{stand}\n", encoding="utf-8")
    k = config.Config(datei=tmp_path / "kassandra.toml")
    k.werkzeuge.kalender = str(tmp_path)
    pruefen._pruefe_stichworte(k, pruefen.Ausgabe())
    assert "3 Arbeitstage" in capsys.readouterr().out
