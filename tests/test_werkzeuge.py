import json
from datetime import datetime

import pytest

from kassandra import werkzeuge as w
from kassandra.werkzeuge.rechnen import ausfuehren_sicher

K = w.Kontext(jetzt=datetime(2026, 12, 20, 17, 30))     # Sonntag, KW 51


async def lauf(name, **args):
    return await w.ausfuehren(name, args, K)


def test_register():
    assert set(w.namen()) >= {"date_diff", "date_info", "date_next_weekday", "date_week_range",
                               "execute_python", "convert_unit", "vector_distance"}
    for s in w.schemas(w.namen()):
        json.dumps(s)
        assert s["function"]["description"] and s["function"]["parameters"]["type"] == "object"
    assert w.schemas(["gibtsnicht"]) == []


@pytest.mark.parametrize("x,text", [(2.0, "2"), (1234567, "1.234.567"), (0.375, "0,375"),
                                    (1234.56789, "1.234,5679"), (2.17479, "2,1748")])
def test_zahl(x, text):
    assert w.zahl(x) == text


async def test_datum():
    r = await lauf("date_diff", date1="2026-12-24", date2=None)
    assert r.wert == 4 and "4 Tage" in r.text and "von 20.12.2026 bis 24.12.2026" in r.text
    r = await lauf("date_diff", date1="10.02.2026", date2="2026-04-20")
    assert r.wert == 69 and "2 Monate, 10 Tage" in r.text
    r = await lauf("date_diff", date1="29.02.2024", date2="2025-02-28")
    assert "0 Jahre, 11 Monate, 30 Tage" in r.text
    assert "KW 11" in (await lauf("date_info", date="2027-03-15")).text
    assert "KW 53 des Jahres 2026" in (await lauf("date_info", date="2027-01-01")).text
    assert "Sonntag, 20. Dezember 2026, KW 51" in (await lauf("date_info", date=None)).text
    assert "Mittwoch, 23. Dezember 2026" in (await lauf("date_next_weekday", weekday="Mittwoch", weeks_ahead=0)).text
    assert "Sonntag, 27. Dezember" in (await lauf("date_next_weekday", weekday="sonntag", weeks_ahead=None)).text
    assert "Freitag, 25. Dezember" in (await lauf("date_next_weekday", weekday="freitag", weeks_ahead=1)).text
    # „Mittwoch in zwei Wochen“ am Sonntag, 20.12. (Fund vom 20.12.2026: vorher 23.12.)
    assert "Mittwoch, 30. Dezember" in (await lauf("date_next_weekday", weekday="mittwoch", weeks_ahead=2)).text
    k_mi = w.Kontext(jetzt=datetime(2026, 12, 16, 9, 0))     # Mittwoch
    r = await w.ausfuehren("date_next_weekday", {"weekday": "montag", "weeks_ahead": 1}, k_mi)
    assert "Montag, 21. Dezember" in r.text
    r = await w.ausfuehren("date_next_weekday", {"weekday": "mittwoch", "weeks_ahead": 0}, k_mi)
    assert "Mittwoch, 23. Dezember" in r.text
    r = await lauf("date_week_range", period="diese_woche")
    assert "Montag, 14. Dezember" in r.text and "Sonntag, 20. Dezember" in r.text
    assert "KW 52" in (await lauf("date_week_range", period="naechste_woche")).text


async def test_datum_fehler():
    assert "kein Datum" in (await lauf("date_diff", date1="Blumenkohl", date2=None)).fehler
    assert "Wochentag" in (await lauf("date_next_weekday", weekday="Fronleichnam", weeks_ahead=0)).fehler
    assert "nicht sinnvoll" in (await lauf("date_next_weekday", weekday="montag", weeks_ahead=-1)).fehler
    assert (await lauf("date_week_range", period="gestern")).fehler
    assert not (await lauf("date_info", date="24.12.")).fehler
    # „morgen“ als Datum: vorher ein Fehler mit Korrekturrunde (Fund vom 20.12.2026)
    assert "Montag, 21. Dezember 2026" in (await lauf("date_info", date="morgen")).text


async def test_rechnen():
    r = await lauf("execute_python", code="distanz = 330\ntempo = 110\nanswer = distanz / tempo\nunit = 'hours'")
    assert r.text == "Ergebnis: 3 Stunden" and r.wert == 3.0
    assert (await lauf("execute_python", code="import math\nanswer = math.sqrt(529)")).text == "Ergebnis: 23"
    assert (await lauf("execute_python", code="answer = 3 / 8")).text == "Ergebnis: 0,375"
    assert (await lauf("execute_python", code="x = 12\nx * 15")).wert == 180     # „answer =“ vergessen
    assert (await lauf("execute_python", code="answer = 0.43 * 60\nunit = 'minutes'")).text == "Ergebnis: 26 Minuten"
    # Wer nach Minuten fragt, bekommt Minuten – nicht „3 Stunden“ (Fund vom 20.12.2026)
    assert (await lauf("execute_python", code="stunden = 3\nanswer = stunden * 60\nunit = 'minutes'")).text \
        == "Ergebnis: 180 Minuten"
    assert (await lauf("execute_python", code="answer = 2.25\nunit = 'hours'")).text == "Ergebnis: 2 Stunden 15 Minuten"
    assert (await lauf("execute_python", code="answer = 0.25\nunit = 'hours'")).text == "Ergebnis: 15 Minuten"


@pytest.mark.parametrize("code,grund", [
    ("import os\nanswer = 1", "Import"),
    ("answer = ().__class__", "Attribute"),
    ("for i in range(3):\n    answer = i", "For"),
    ("answer = open('/etc/passwd')", "Funktion"),
    ("def f():\n    return 1\nanswer = f()", "FunctionDef"),
    ("answer = 'text'", "keine Zahl"),
    ("x = 1", "answer"),
    ("answer = (", "Syntaxfehler"),
])
async def test_sandbox_lehnt_ab(code, grund):
    r = await lauf("execute_python", code=code)
    assert grund in r.fehler and r.text.startswith("Fehler:")


def test_sandbox_zeitlimit():
    assert "Zeitlimit" in ausfuehren_sicher("answer = 9 ** 9 ** 9", zeitlimit=1)["fehler"]


async def test_einheiten_und_vektor():
    r = await lauf("convert_unit", value=3.5, from_unit="Kilometer", to_unit="Meilen")
    assert r.text == "3,5 km = 2,1748 miles"
    assert (await lauf("convert_unit", value=75, from_unit="°F", to_unit="celsius")).text.endswith("23,8889 celsius")
    assert (await lauf("convert_unit", value=4, from_unit="gallon", to_unit="liter")).wert == pytest.approx(15.14164)
    assert (await lauf("convert_unit", value=2, from_unit="liter", to_unit="gallon")).wert == pytest.approx(0.528344, 1e-4)
    assert "execute_python" in (await lauf("convert_unit", value=1, from_unit="stunden", to_unit="minuten")).fehler
    r = await lauf("vector_distance", moves=[{"direction": "nord", "distance": 11}, {"direction": "ost", "distance": 5},
                                             {"direction": "süd", "distance": 12}])
    assert r.wert == pytest.approx(5.099, 1e-3) and "Osten" in r.text
    assert (await lauf("vector_distance", moves=[{"direction": "oben", "distance": 1}])).fehler


async def test_unbekannt_und_falsche_argumente():
    assert "Unbekanntes Werkzeug" in (await lauf("zauberei")).fehler
    assert "Ungültige Argumente" in (await lauf("convert_unit", value="viel", from_unit="km", to_unit="m")).fehler
