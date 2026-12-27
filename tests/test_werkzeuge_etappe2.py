import re
import sys
import types
from datetime import datetime

import pytest

from kassandra import config, werkzeuge as w
from kassandra.werkzeuge import etf as etf_modul, wetter as wetter_modul


def _kontext(**werkzeug_cfg):
    c = config.Config()
    for k, v in werkzeug_cfg.items():
        setattr(c.werkzeuge, k, v)
    return w.Kontext(jetzt=datetime(2026, 12, 20, 17, 30), config=c)     # Sonntag


# --- Kalender ---------------------------------------------------------------------------

ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//DE
BEGIN:VEVENT
UID:frueh-1
DTSTART;TZID=Europe/Berlin:20261221T060000
DTEND;TZID=Europe/Berlin:20261221T140000
RRULE:FREQ=DAILY;COUNT=3
SUMMARY:Frühdienst
END:VEVENT
BEGIN:VEVENT
UID:urlaub-1
DTSTART;VALUE=DATE:20261228
DTEND;VALUE=DATE:20261231
SUMMARY:Urlaub
LOCATION:Ostsee
END:VEVENT
BEGIN:VEVENT
UID:zahnarzt-1
DTSTART:20261223T150000Z
DTEND:20261223T153000Z
SUMMARY:Zahnarzt
DESCRIPTION:Kontrolle
END:VEVENT
END:VCALENDAR
"""


@pytest.fixture
def kalender(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.ics").write_text(ICS)
    (tmp_path / "kaputt.ics").write_text("kein ics")
    return str(tmp_path)


async def test_kalender_naechste_woche(kalender):
    r = await w.ausfuehren("calendar_get", {"zeitraum": "nächste Woche"}, _kontext(kalender=kalender))
    assert r.ok, r.fehler
    assert "GENAU 4 Termin(e)" in r.text
    assert "Frühdienst 06:00–14:00: Montag bis Mittwoch (21.–23. Dezember)" in r.text
    assert "Zahnarzt 16:00–16:30: Mittwoch, 23. Dezember" in r.text          # UTC → Berlin
    assert "- FREI: Freitag, 25. Dezember (1. Weihnachtstag); Samstag, 26. Dezember (2. Weihnachtstag)" in r.text
    assert "- FREI (Wochenende): Sonntag, 27. Dezember" in r.text
    assert "- NICHTS EINGETRAGEN (weder Dienst noch frei): Donnerstag, 24. Dezember" in r.text
    assert "1 Kalenderdatei(en)/Termin(e) waren nicht lesbar" in r.text


async def test_kalender_ganztags_und_kw(kalender):
    r = await w.ausfuehren("calendar_get", {"zeitraum": "KW 53 2026"}, _kontext(kalender=kalender))
    assert "Urlaub ganztägig: Montag bis Mittwoch (28.–30. Dezember)" in r.text and "- Urlaub: Ort: Ostsee" in r.text
    r = await w.ausfuehren("calendar_get", {"zeitraum": "2026-12-24"}, _kontext(kalender=kalender))
    assert r.text.startswith("Keine Termine eingetragen: Donnerstag, 24.12.2026.") and "nicht dass der Tag frei ist" in r.text
    r = await w.ausfuehren("calendar_get", {"zeitraum": "morgen"}, _kontext(kalender=kalender))
    assert "GENAU 1 Termin" in r.text
    r = await w.ausfuehren("calendar_get", {"zeitraum": "KW 54"}, _kontext(kalender=kalender))
    assert "Ungültige Kalenderwoche" in r.fehler


async def test_kalender_naechster_termin(kalender):
    # „Wann ist mein nächster Frühdienst?“ – vorher nur „nächste Woche“ (Fund vom 20.12.2026)
    r = await w.ausfuehren("calendar_get", {"suche": "früh"}, _kontext(kalender=kalender))
    assert "der nächste ist morgen" in r.text and r.text.count("- Frühdienst") == 3
    r = await w.ausfuehren("calendar_get", {"suche": "Urlaub", "zeitraum": None}, _kontext(kalender=kalender))
    assert "in 8 Tagen" in r.text
    r = await w.ausfuehren("calendar_get", {"suche": "Spät"}, _kontext(kalender=kalender))
    assert r.text.startswith("Kein Termin mit „Spät“")
    r = await w.ausfuehren("calendar_get", {"suche": "Zahnarzt", "zeitraum": "nächste Woche"}, _kontext(kalender=kalender))
    assert "GENAU 1 Termin" in r.text
    # Suchwort trifft keinen Termin: alle Termine statt „keine“
    r = await w.ausfuehren("calendar_get", {"suche": "Kino", "zeitraum": "nächste Woche"}, _kontext(kalender=kalender))
    assert r.text.startswith("Kein Termin enthält „Kino“") and "GENAU 4 Termin(e)" in r.text


async def test_kalender_ohne_ordner():
    assert w.namen(config.Config()).count("calendar_get") == 0
    r = await w.ausfuehren("calendar_get", {"zeitraum": "heute"}, _kontext(kalender="/gibt/es/nicht"))
    assert "nicht gefunden" in r.fehler


# --- Wetter -----------------------------------------------------------------------------

@pytest.fixture
def netz(monkeypatch):
    aufrufe = []

    async def falsch_holen(url, parameter=None, kopf=None, zeitlimit=10, dienst=""):
        aufrufe.append((url, parameter))
        if "nominatim" in url:
            return [] if parameter["q"] == "Atlantis" else [{"lat": "51.05", "lon": "13.74", "display_name": f"{parameter['q']}, Sachsen"}]
        if "hourly" in parameter:
            zeiten = [f"2026-12-{t:02d}T{h:02d}:00" for t in (20, 21) for h in range(24)]
            temps = [8 - (i % 24) * 0.25 if i < 24 else 2 + abs(7 - (i - 24)) * 0.3 for i in range(48)]
            return {"utc_offset_seconds": 3600,
                    "daily": {"sunrise": ["2026-12-20T08:13", "2026-12-21T08:14"], "sunset": ["2026-12-20T15:55", "2026-12-21T15:56"]},
                    "hourly": {"time": zeiten, "temperature_2m": temps, "precipitation": [0.1] * 48,
                               "precipitation_probability": [30] * 40 + [70] * 8, "weather_code": [3] * 48,
                               "wind_speed_10m": [10] * 48}}
        if "current" in parameter:
            return {"current": {"weather_code": 3, "temperature_2m": 2.5, "apparent_temperature": -1.0, "wind_speed_10m": 12},
                    "daily": {"precipitation_probability_max": [10], "sunrise": ["2026-12-20T08:10"], "sunset": ["2026-12-20T15:55"]}}
        tage = ["2026-12-21", "2026-12-22"][: 1 if parameter["start_date"] == parameter["end_date"] else 2]
        return {"daily": {"time": tage, "weather_code": [61, 63][:len(tage)], "temperature_2m_min": [-1, 0][:len(tage)],
                          "temperature_2m_max": [4, 99][:len(tage)], "wind_speed_10m_max": [20, 25][:len(tage)],
                          "precipitation_sum": [0.0, 7.2][:len(tage)], "precipitation_probability_max": [10, 80][:len(tage)]}}

    monkeypatch.setattr(wetter_modul, "json_holen", falsch_holen)
    wetter_modul._orte.clear()
    wetter_modul._aktuell.clear()
    return aufrufe


async def test_wetter_morgen(netz):
    r = await w.ausfuehren("weather", {"city": "Dresden", "zeitraum": "morgen"}, _kontext())
    assert r.ok, r.fehler
    assert "Dresden, Vorhersage für 21.12.2026:" in r.text
    assert "Montag 21.12.: bewölkt, -1 bis 4 °C" in r.text                     # Regen-Code ohne Regen bei 10 % → bewölkt
    assert "Einordnung: Niederschlag unwahrscheinlich; erwartete Menge: keine" in r.text
    assert netz[-1][1]["start_date"] == "2026-12-21"


async def test_wetter_wochentag_und_unklare_angabe(netz):
    r = await w.ausfuehren("weather", {"city": "Dresden", "zeitraum": "Montag"}, _kontext())
    assert r.ok and netz[-1][1]["start_date"] == "2026-12-21" == netz[-1][1]["end_date"]
    vorher = len(netz)
    r = await w.ausfuehren("weather", {"city": "Dresden", "zeitraum": "irgendwann"}, _kontext())
    assert not r.ok and "nicht verstanden" in r.fehler and len(netz) == vorher        # kein Abruf


async def test_wetter_zeitraum_plausibilitaet_und_heimatort(netz):
    r = await w.ausfuehren("weather", {"city": None, "zeitraum": "21.12.2026 bis 22.12.2026"},
                           _kontext(heimatort="Leipzig"))
    assert "Leipzig, Vorhersage für 21.12.2026 bis 22.12.2026" in r.text
    assert "Dienstag 22.12.: Regen" in r.text and "wahrscheinlich; erwartete Menge: mäßig" in r.text
    assert r.warnungen == ["temperatur 99 außerhalb -70.0–60.0"]


async def test_wetter_jetzt_mit_zwischenspeicher(netz):
    r = await w.ausfuehren("weather", {"city": "Dresden"}, _kontext())
    assert r.text.startswith("Dresden, jetzt: bedeckt, 2,5 °C, gefühlt -1 °C") and "Sonnenaufgang 08:10" in r.text
    anzahl = len(netz)
    await w.ausfuehren("weather", {"city": "dresden"}, _kontext())
    assert len(netz) == anzahl                                      # Ort und Wetter aus dem Zwischenspeicher


async def test_wetter_heute_nacht(netz):
    # „Wie kalt wird es heute Nacht?“ – vorher nur Tageswerte (Fund vom 20.12.2026)
    r = await w.ausfuehren("weather", {"city": "Stuttgart", "zeitraum": "heute Nacht"}, _kontext())   # 17:30 Uhr
    assert r.ok, r.fehler
    assert "Nacht vom 20.12. auf 21.12. (Sonnenuntergang 15:55, Sonnenaufgang 08:14; " in r.text
    assert "stündliche Vorhersage 17:00–09:14 Uhr" in r.text                # ab jetzt bis Aufgang + 1 h
    assert "tiefste Temperatur 2 °C gegen 07:00 Uhr" in r.text and "höchste 4,1 °C" in r.text
    assert "Niederschlag zusammen 1,7 mm" in r.text and "Regenwahrscheinlichkeit 30 %" in r.text
    assert netz[-1][1]["start_date"] == "2026-12-20" and netz[-1][1]["end_date"] == "2026-12-21"


def test_nachtfenster():
    from kassandra.werkzeuge.wetter import nachtfenster
    t = datetime
    # Winter, nachmittags: ab Sonnenuntergang bis Aufgang + 1 h
    assert nachtfenster(t(2026, 12, 20, 15, 10), t(2026, 12, 20, 15, 55), t(2026, 12, 20, 8, 13), t(2026, 12, 21, 8, 14)) \
        == (t(2026, 12, 20, 15), t(2026, 12, 21, 9, 14))
    # Winter, spät abends: ab jetzt
    assert nachtfenster(t(2026, 12, 20, 22, 40), t(2026, 12, 20, 15, 55), t(2026, 12, 20, 8, 13), t(2026, 12, 21, 8, 14)) \
        == (t(2026, 12, 20, 22), t(2026, 12, 21, 9, 14))
    # nach Mitternacht: Rest der laufenden Nacht
    assert nachtfenster(t(2026, 12, 21, 2, 5), t(2026, 12, 21, 15, 56), t(2026, 12, 21, 8, 14), t(2026, 12, 22, 8, 14)) \
        == (t(2026, 12, 21, 2), t(2026, 12, 21, 9, 14))
    # Sommer: Beginn spätestens 20 Uhr, Ende kurz nach dem frühen Sonnenaufgang
    assert nachtfenster(t(2026, 6, 20, 12, 0), t(2026, 6, 20, 21, 33), t(2026, 6, 20, 4, 43), t(2026, 6, 21, 4, 43)) \
        == (t(2026, 6, 20, 20), t(2026, 6, 21, 5, 43))
    # ohne Sonnenzeiten (Polarnacht): fest 18 bis 8 Uhr
    assert nachtfenster(t(2026, 12, 20, 12, 0), None, None, None) == (t(2026, 12, 20, 18), t(2026, 12, 21, 8))


async def test_wetter_fehler(netz):
    assert "nicht gefunden" in (await w.ausfuehren("weather", {"city": "Atlantis"}, _kontext())).fehler
    r = await w.ausfuehren("weather", {"city": "Dresden", "zeitraum": "1.12.2026 bis 30.1.2027"}, _kontext())
    assert r.ok and "gibt es noch keine Vorhersage" in r.text             # abgeschnitten statt abgelehnt
    netz_vorher = len(netz) if isinstance(netz, list) else 0
    r = await w.ausfuehren("weather", {"city": "Dresden", "zeitraum": "1.3.2027"}, _kontext())
    assert r.ok and r.text.startswith("Für 1.3.2027 gibt es noch keine Vorhersage. Sie reicht nur bis")
    assert (len(netz) if isinstance(netz, list) else 0) == netz_vorher


async def test_sonne_fuer_einen_zeitraum():
    r = await w.ausfuehren("astro", {"object": "sonne", "date": "Februar 2027"}, _kontext())
    assert r.ok and "am_ende_des_zeitraums: 28.02.2027" in r.text and r.text.count("sonnenuntergang") == 2


# --- Astro ------------------------------------------------------------------------------

async def test_astro_sonne_morgen_und_mond():
    r = await w.ausfuehren("astro", {"object": "Sun", "date": "2026-12-21"}, _kontext())
    assert "sonnenaufgang: 08:1" in r.text and "sonnenuntergang: 15:5" in r.text and "Schütze" in r.text
    assert "ort_und_tag: Berlin, 21.12.2026" in r.text
    r = await w.ausfuehren("astro", {"object": "mond"}, _kontext(heimatort="Hamburg", breite=53.55, laenge=9.99))
    km = int(re.search(r"entfernung_von_der_erde: ~?([\d.]+) km", r.text)[1].replace(".", ""))
    assert "Hamburg" in r.text and "% beleuchtet" in r.text and 356_000 <= km <= 407_000
    assert r.wert is None                   # Zeiten, Phase oder Entfernung: kein eindeutiges letztes Ergebnis


async def test_astro_zwei_objekte_und_fehler():
    r = await w.ausfuehren("astro", {"object": "mars", "object2": "erde"}, _kontext())
    assert r.text.startswith("objekt: mars")                       # „erde“ als object2 wird ignoriert
    r = await w.ausfuehren("astro", {"object": "mars", "object2": "jupiter"}, _kontext())
    assert "winkelabstand_am_himmel" in r.text and "entfernung_zwischen_den_objekten" in r.text
    assert "Unbekanntes Objekt" in (await w.ausfuehren("astro", {"object": "pluto"}, _kontext())).fehler
    r = await w.ausfuehren("astro", {"object": "custom", "distance_km": 1000, "speed_kmh": 100}, _kontext())
    assert "reisezeit_bei_100_kmh: 10 Stunden" in r.text


# --- ETF --------------------------------------------------------------------------------

class _Tabelle:
    """Minimaler Ersatz für einen pandas-DataFrame, so weit etf.py ihn nutzt."""

    def __init__(self, schluss):
        self.schluss, self.empty = schluss, not schluss
        self.index = [datetime(2026, 12, 17), datetime(2026, 12, 18)][-len(schluss):] if schluss else []
        self.iloc = self

    def __len__(self):
        return len(self.schluss)

    def __getitem__(self, x):
        if isinstance(x, int):
            return {"Close": self.schluss[x]}
        if x == "Close":
            return types.SimpleNamespace(notna=lambda: self)
        return self


@pytest.fixture
def yahoo(monkeypatch):
    modul = types.ModuleType("yfinance")

    class Ticker:
        def __init__(self, symbol):
            self.ticker = symbol
            self.history_metadata = {"longName": "iShares Core MSCI World", "currency": "EUR"}

        def history(self, **_):
            return _Tabelle([] if self.ticker == "LEER" else [100.0, 101.5])

    modul.Ticker = Ticker
    monkeypatch.setitem(sys.modules, "yfinance", modul)

    async def aufloesen(isin):
        return "EUNL.DE"
    monkeypatch.setattr(etf_modul, "isin_aufloesen", aufloesen)
    etf_modul._kurse.clear()


async def test_etf(yahoo):
    r = await w.ausfuehren("etf", {"symbol": "ie00b4l5y983"}, _kontext())
    assert r.ok, r.fehler
    assert "symbol: EUNL.DE" in r.text and "kurs: 101,5 EUR" in r.text and "+1,5 (+1,5 %)" in r.text
    assert "Keine Kursdaten" in (await w.ausfuehren("etf", {"symbol": "LEER"}, _kontext())).fehler


def test_etf_verfuegbarkeit(monkeypatch):
    c = config.Config()
    monkeypatch.setattr(etf_modul, "yfinance_da", lambda: True)
    assert "etf" in w.namen(c)
    c.werkzeuge.etf = False
    assert "etf" not in w.namen(c)


def test_datum_lesen_wochentag():
    from datetime import date
    from kassandra.werkzeuge.datum import datum_lesen
    sonntag = date(2026, 12, 20)
    assert datum_lesen("Dienstag", sonntag) == date(2026, 12, 22)
    assert datum_lesen("am Montag", sonntag) == date(2026, 12, 21)
    assert datum_lesen("sonntag", sonntag) == sonntag              # heute ist Sonntag
    assert datum_lesen("Samstag", sonntag) == date(2026, 12, 26)
    assert datum_lesen("Sonntag, 20. Dezember 2026", sonntag) == sonntag     # Format der Systemzeit
    assert datum_lesen("15. März 2027", sonntag) == date(2027, 3, 15)


async def test_city_distance(monkeypatch):
    from kassandra.werkzeuge import entfernung
    orte = {"berlin": (52.52, 13.405, "Berlin"), "köln": (50.938, 6.957, "Köln"), "wolfenbüttel": (52.16, 10.54, "Wolfenbüttel")}

    async def finden(name):
        return orte[name.lower()]
    monkeypatch.setattr(entfernung, "ort_finden", finden)
    r = await w.ausfuehren("city_distance", {"from_place": "Berlin", "to_place": "Köln"}, _kontext())
    assert r.ok, r.fehler
    assert r.text.startswith("Luftlinie Berlin → Köln: 477 km (297 Meilen), Köln liegt von Berlin aus Richtung Westen")
    assert r.wert == 477.4
    r = await w.ausfuehren("city_distance", {"from_place": None, "to_place": "Berlin"},
                           w.Kontext(jetzt=datetime(2026, 12, 20), config=None, heimatort="Wolfenbüttel"))
    assert "Wolfenbüttel → Berlin: 199 km" in r.text and "Berlin liegt von Wolfenbüttel aus Richtung Osten" in r.text


async def test_kalender_monat(kalender):
    r = await w.ausfuehren("calendar_get", {"zeitraum": "Dezember 2026"}, _kontext(kalender=kalender))
    assert r.ok, r.fehler
    assert "Frühdienst 06:00–14:00: Montag bis Mittwoch (21.–23. Dezember)" in r.text
    assert "Montag bis Mittwoch (28.–30. Dezember) (Urlaub)" in r.text      # Einteilung auch für einen Monat


def _schichtplan(ordner, tage):
    from datetime import date, timedelta
    ereignisse = []
    for i in range(tage):
        d = date(2027, 1, 1) + timedelta(days=i)
        titel = ["Frühschicht", "Spätschicht", "Nachtschicht"][i // 5 % 3]
        ereignisse.append(f"BEGIN:VEVENT\r\nUID:s{i}\r\nSUMMARY:{titel}\r\nDTSTART:{d:%Y%m%d}T060000\r\n"
                          f"DTEND:{d:%Y%m%d}T143500\r\nDESCRIPTION:{'Notiz ' * 20}\r\nEND:VEVENT\r\n")
    (ordner / "plan.ics").write_text("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:t\r\n" + "".join(ereignisse)
                                     + "END:VCALENDAR\r\n", encoding="utf-8")


async def test_kalender_bleibt_kurz_auch_fuer_ein_ganzes_jahr(tmp_path):
    from kassandra.werkzeuge.kalender import MAX_ZEICHEN
    _schichtplan(tmp_path, 365)
    k = _kontext(kalender=str(tmp_path))
    jahr = {"zeitraum": "2027"}
    r = await w.ausfuehren("calendar_get", jahr, k)
    assert r.ok and len(r.text) <= MAX_ZEICHEN + 200 and "GENAU 365" in r.text
    monat = await w.ausfuehren("calendar_get", {"zeitraum": "Februar 2027"}, k)
    assert "GENAU 28" in monat.text and "Februar" in monat.text and len(monat.text) <= MAX_ZEICHEN + 200
    woche = await w.ausfuehren("calendar_get", {"zeitraum": "KW 5 2027"}, k)
    assert woche.text.count("Notiz Notiz") < 25 and len(woche.text) < 900       # dieselbe Notiz nur einmal
    assert "Einzelheiten" in monat.text and len(monat.text) < 1500
    r = await w.ausfuehren("calendar_get", {**jahr, "suche": "Christi Himmelfahrt"}, k)
    assert r.ok and r.text.startswith("Kein Termin mit „Christi Himmelfahrt“") and "Frühschicht" not in r.text


def test_je_monat_bei_sehr_vielen_verschiedenen_terminen():
    from datetime import date, timedelta
    from kassandra.werkzeuge.kalender import MAX_ZEICHEN, darstellen
    termine = [{"titel": f"Termin Nummer {i}", "beginn": date(2027, 1, 1) + timedelta(days=i % 365), "ende": None,
                "ganztags": True, "letzter_tag": None, "details": "", "ort": ""} for i in range(900)]
    text = darstellen("Kopf", termine, date(2027, 1, 1), date(2027, 12, 31))
    assert len(text) <= MAX_ZEICHEN + 50 and "Januar 2027" in text and "Dezember 2027" in text
