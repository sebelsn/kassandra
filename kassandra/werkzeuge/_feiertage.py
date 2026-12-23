"""Feiertage und Gedenktage als Datum – bewegliche über die Osterformel, feste direkt.

datum_lesen() versteht die Namen, damit gelten sie überall, wo Datumsangaben gelesen werden (date_diff, date_info,
Wetter, Kalender).
# Regel: datum.feiertage
"""

from __future__ import annotations

import re
from datetime import date, timedelta


def ostersonntag(jahr: int) -> date:
    """Gregorianischer Kalender, Algorithmus nach Gauß in der Form von Meeus/Jones/Butcher."""
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    monat, tag = divmod(h + l - 7 * m + 114, 31)
    return date(jahr, monat, tag + 1)


def _ostern(tage: int):
    return lambda j: ostersonntag(j) + timedelta(days=tage)


def _fest(monat: int, tag: int):
    return lambda j: date(j, monat, tag)


def _erster_advent(j: int) -> date:
    weihnachten = date(j, 12, 25)
    return weihnachten - timedelta(days=weihnachten.weekday() + 1 + 21)     # 4. Sonntag vor dem 25.12.


def _nter_wochentag(monat: int, wochentag: int, n: int):
    def rechnen(j: int) -> date:
        erster = date(j, monat, 1)
        return erster + timedelta(days=(wochentag - erster.weekday()) % 7 + 7 * (n - 1))
    return rechnen


FEIERTAGE = {
    "neujahr": _fest(1, 1),
    "heilige drei könige": _fest(1, 6), "dreikönigstag": _fest(1, 6),
    "valentinstag": _fest(2, 14),
    "weiberfastnacht": _ostern(-52),
    "rosenmontag": _ostern(-48),
    "faschingsdienstag": _ostern(-47), "fastnacht": _ostern(-47),
    "aschermittwoch": _ostern(-46),
    "palmsonntag": _ostern(-7),
    "gründonnerstag": _ostern(-3),
    "karfreitag": _ostern(-2),
    "karsamstag": _ostern(-1),
    "ostern": _ostern(0), "ostersonntag": _ostern(0),
    "ostermontag": _ostern(1),
    "tag der arbeit": _fest(5, 1), "maifeiertag": _fest(5, 1), "1. mai": _fest(5, 1),
    "muttertag": _nter_wochentag(5, 6, 2),
    "christi himmelfahrt": _ostern(39), "himmelfahrt": _ostern(39), "vatertag": _ostern(39),
    "pfingsten": _ostern(49), "pfingstsonntag": _ostern(49),
    "pfingstmontag": _ostern(50),
    "fronleichnam": _ostern(60),
    "tag der deutschen einheit": _fest(10, 3),
    "erntedankfest": _nter_wochentag(10, 6, 1), "erntedank": _nter_wochentag(10, 6, 1),
    "reformationstag": _fest(10, 31), "halloween": _fest(10, 31),
    "allerheiligen": _fest(11, 1),
    "martinstag": _fest(11, 11), "sankt martin": _fest(11, 11),
    "buß- und bettag": lambda j: date(j, 11, 22) - timedelta(days=(date(j, 11, 22).weekday() - 2) % 7),
    "volkstrauertag": lambda j: _erster_advent(j) - timedelta(days=14),
    "totensonntag": lambda j: _erster_advent(j) - timedelta(days=7),
    "erster advent": _erster_advent, "1. advent": _erster_advent,
    "zweiter advent": lambda j: _erster_advent(j) + timedelta(days=7),
    "2. advent": lambda j: _erster_advent(j) + timedelta(days=7),
    "dritter advent": lambda j: _erster_advent(j) + timedelta(days=14),
    "3. advent": lambda j: _erster_advent(j) + timedelta(days=14),
    "vierter advent": lambda j: _erster_advent(j) + timedelta(days=21),
    "4. advent": lambda j: _erster_advent(j) + timedelta(days=21),
    "nikolaus": _fest(12, 6), "nikolaustag": _fest(12, 6),
    "heiligabend": _fest(12, 24), "heiliger abend": _fest(12, 24),
    "weihnachten": _fest(12, 25), "erster weihnachtstag": _fest(12, 25), "1. weihnachtstag": _fest(12, 25),
    "zweiter weihnachtstag": _fest(12, 26), "2. weihnachtstag": _fest(12, 26),
    "zweiter weihnachtsfeiertag": _fest(12, 26), "2. weihnachtsfeiertag": _fest(12, 26),
    "erster weihnachtsfeiertag": _fest(12, 25), "1. weihnachtsfeiertag": _fest(12, 25),
    "silvester": _fest(12, 31),
}

# Gesetzliche Feiertage in Brandenburg (dort auch Oster- und Pfingstsonntag)
BRANDENBURG = {"Neujahr": _fest(1, 1), "Karfreitag": _ostern(-2), "Ostersonntag": _ostern(0), "Ostermontag": _ostern(1),
               "Tag der Arbeit": _fest(5, 1), "Christi Himmelfahrt": _ostern(39), "Pfingstsonntag": _ostern(49),
               "Pfingstmontag": _ostern(50), "Tag der Deutschen Einheit": _fest(10, 3), "Reformationstag": _fest(10, 31),
               "1. Weihnachtstag": _fest(12, 25), "2. Weihnachtstag": _fest(12, 26)}


def gesetzlicher_feiertag(tag: date) -> str:
    """Name des gesetzlichen Feiertags in Brandenburg oder „“."""
    return next((name for name, rechnen in BRANDENBURG.items() if rechnen(tag.year) == tag), "")


_MUSTER = re.compile(r"^(?:am |an |zu |zum |zur |bis |nach )?(?:dem |den |der )?(?P<name>.+?)(?:\s+(?P<jahr>\d{4}))?$")


def feiertag_lesen(text: str, heute: date | None) -> date | None:
    """„Ostern“, „Pfingstmontag 2027“, „am Heiligabend“ → Datum. Ohne Jahr: der nächste ab heute (heute zählt mit).
    None, wenn es kein bekannter Feiertag ist."""
    t = " ".join(str(text).lower().replace("buss", "buß").split()).rstrip(".!?")
    m = _MUSTER.match(t)
    if not m:
        return None
    name = m.group("name").replace("bußtag", "buß- und bettag").replace("buß und bettag", "buß- und bettag")
    rechnen = FEIERTAGE.get(name)
    if rechnen is None:
        return None
    if m.group("jahr"):
        return rechnen(int(m.group("jahr")))
    if heute is None:
        return None
    d = rechnen(heute.year)
    return d if d >= heute else rechnen(heute.year + 1)
