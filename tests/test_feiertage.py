"""Feiertage: Osterformel, abhängige und feste Feiertage, Lesen in datum_lesen und date_diff."""

from __future__ import annotations

import asyncio
from datetime import date, datetime

import pytest

from kassandra import werkzeuge as w
from kassandra.werkzeuge._feiertage import feiertag_lesen, ostersonntag
from kassandra.werkzeuge.datum import datum_lesen


@pytest.mark.parametrize("jahr, ostern", [(2024, date(2024, 3, 31)), (2025, date(2025, 4, 20)),
                                          (2026, date(2026, 4, 5)), (2027, date(2027, 3, 28)),
                                          (2028, date(2028, 4, 16)), (2038, date(2038, 4, 25)),
                                          (2285, date(2285, 3, 22)), (1954, date(1954, 4, 18))])
def test_osterformel(jahr, ostern):
    assert ostersonntag(jahr) == ostern


def test_feiertage_2027():
    f = lambda name: feiertag_lesen(name + " 2027", None)
    assert f("Karfreitag") == date(2027, 3, 26) and f("Ostermontag") == date(2027, 3, 29)
    assert f("Christi Himmelfahrt") == date(2027, 5, 6) and f("Pfingsten") == date(2027, 5, 16)
    assert f("Pfingstmontag") == date(2027, 5, 17) and f("Fronleichnam") == date(2027, 5, 27)
    assert f("Rosenmontag") == date(2027, 2, 8) and f("Aschermittwoch") == date(2027, 2, 10)
    assert f("Muttertag") == date(2027, 5, 9) and f("Erntedankfest") == date(2027, 10, 3)
    assert f("Buß- und Bettag") == date(2027, 11, 17) and f("Bußtag") == date(2027, 11, 17)
    assert f("1. Advent") == date(2027, 11, 28) and f("Totensonntag") == date(2027, 11, 21)
    assert f("Tag der Deutschen Einheit") == date(2027, 10, 3) and f("Silvester") == date(2027, 12, 31)
    assert feiertag_lesen("1. Advent 2026", None) == date(2026, 11, 29)
    assert feiertag_lesen("Buß- und Bettag 2026", None) == date(2026, 11, 18)


def test_ohne_jahr_der_naechste_ab_heute():
    heute = date(2026, 12, 22)
    assert feiertag_lesen("Ostern", heute) == date(2027, 3, 28)
    assert feiertag_lesen("am Heiligabend", heute) == date(2026, 12, 24)
    assert feiertag_lesen("Heiligabend", date(2026, 12, 24)) == date(2026, 12, 24)     # heute zählt
    assert feiertag_lesen("Heiligabend", date(2026, 12, 25)) == date(2027, 12, 24)
    assert feiertag_lesen("bis Weihnachten", heute) == date(2026, 12, 25)
    assert feiertag_lesen("Dienstag", heute) is None and feiertag_lesen("Ostern", None) is None
    assert datum_lesen("Pfingstmontag", heute) == date(2027, 5, 17)
    assert datum_lesen("2027-03-28", heute) == date(2027, 3, 28)                      # Rest unverändert


def test_date_diff_bis_ostern():
    k = w.Kontext(jetzt=datetime(2026, 12, 21, 18, 0))
    r = asyncio.run(w.ausfuehren("date_diff", {"date1": "heute", "date2": "Ostern"}, k))
    assert r.ok and r.wert == 97
    assert "Ostern = Sonntag, 28. März 2027" in r.text and r.text.startswith("97 Tage = 13 Wochen und 6 Tage = ")
