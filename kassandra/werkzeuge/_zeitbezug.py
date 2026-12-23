"""Zeitangaben in Worten → (erster Tag, letzter Tag). Die einzige Stelle, an der Kalender und Wetter Zeiträume lesen.

Das Modell schreibt die Zeitangabe so in ein Textfeld, wie der Nutzer sie nennt; gerechnet wird hier.
# Regel: kalender.ein_zeitraum

Zwei Regeln für Mehrdeutiges:
- Ohne Jahr (KW, Monat, „24.12.“) gilt das nächste Vorkommen – außer das letzte ist höchstens acht Wochen her
  („im November“, gefragt im Dezember, meint den vergangenen).
- „Wochenende“ am Samstag oder Sonntag ist das laufende, „nächstes Wochenende“ das darauf folgende.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from . import WerkzeugFehler
from ..zeit import MONATE, WOCHENTAGE
from ._feiertage import feiertag_lesen, ostersonntag
from .datum import datum_lesen

BEISPIELE = ("„heute“, „morgen“, „Dienstag“, „diese Woche“, „nächste Woche“, „Wochenende“, „KW 44“, „Februar 2027“, "
             "„24.12.2026“, „1.2. bis 14.2.“, „nächste 14 Tage“, „Ostermontag“, „Woche nach Ostern 2027“, „2027“")
RUECKBLICK = timedelta(weeks=8)
_TAG = timedelta(days=1)
_ZAHLWORT = {w: i for i, w in enumerate(
    "null ein zwei drei vier fünf sechs sieben acht neun zehn elf zwölf".split())} | {"einem": 1, "einer": 1, "eine": 1}
_MONAT = {m.lower(): i for i, m in enumerate(MONATE, 1)} | {"jänner": 1}
_TAGE = {t.lower(): i for i, t in enumerate(WOCHENTAGE)} | {"sonnabend": 5}
_NAECHST = r"(?:nächste|kommende)[rnsm]?"
_DIES = r"(?:diese|laufende|aktuelle)[rnsm]?"
_LETZT = r"(?:letzte|vorige|vergangene)[rnsm]?"
_VORSATZ = re.compile(r"^(?:am|an|im|in der|in den|in|für|vom|von|über|zu|zum|während|den|dem|der|die|das)\s+")


class _Unklar(Exception):
    pass


def _naechstes(kandidaten: list[tuple[date, date]], heute: date) -> tuple[date, date]:
    """Von mehreren Jahren das nächste Vorkommen, das nicht länger als RUECKBLICK vorbei ist."""
    for von, bis in sorted(kandidaten):
        if bis >= heute - RUECKBLICK:
            return von, bis
    raise _Unklar


def _monat(nr: int, jahr: int) -> tuple[date, date]:
    return date(jahr, nr, 1), date(jahr, nr, calendar.monthrange(jahr, nr)[1])


def _kw(nr: int, jahr: int) -> tuple[date, date]:
    return date.fromisocalendar(jahr, nr, 1), date.fromisocalendar(jahr, nr, 7)


def _jahre(heute: date) -> range:
    return range(heute.year - 1, heute.year + 2)


def _woche(heute: date, n: int) -> tuple[date, date]:
    montag = heute - timedelta(days=heute.weekday()) + timedelta(weeks=n)
    return montag, montag + timedelta(days=6)


def _feiertage(t: str, heute: date) -> tuple[date, date] | None:
    """„Ostern“, „Pfingsten“ und „Weihnachten“ sind im Kalender mehrere Tage, alle anderen einer."""
    m = re.fullmatch(r"(ostern|pfingsten|weihnachten)(?:\s+(\d{4}))?", t)
    if m:
        def tage(j: int) -> tuple[date, date]:
            o = ostersonntag(j)
            return {"ostern": (o - 2 * _TAG, o + _TAG), "pfingsten": (o + 49 * _TAG, o + 50 * _TAG),
                    "weihnachten": (date(j, 12, 24), date(j, 12, 26))}[m.group(1)]
        if m.group(2):
            return tage(int(m.group(2)))
        return next(z for z in map(tage, _jahre(heute)) if z[1] >= heute)
    d = feiertag_lesen(t, heute)
    return (d, d) if d else None


def _einzeln(t: str, heute: date) -> tuple[date, date]:
    t = t.strip(" ,.") if re.search(r"[a-zäöü]\.?$", t) else t.strip(" ,")
    while (kurz := _VORSATZ.sub("", t)) != t:
        t = kurz
    if not t:
        raise _Unklar
    if m := re.fullmatch(r"karwoche(.*)", t):
        ende = _einzeln("ostern" + m.group(1), heute)[1]
        return ende - 7 * _TAG, ende - _TAG
    t = re.sub(r"^(ostern?|pfingst(?:en)?|weihnachts?)woche\b", lambda m: "woche nach " + {
        "o": "ostern", "p": "pfingsten", "w": "weihnachten"}[m.group(1)[0]], t)
    if m := re.fullmatch(r"(?:(?:ganze )?woche )?nach (.+)", t):
        # Endet das Ereignis an einem Montag (Ostern, Pfingsten), ist der Rest dieser Woche gemeint, sonst die folgende.
        ende = _einzeln(m.group(1), heute)[1]
        montag = ende - ende.weekday() * _TAG + (0 if ende.weekday() == 0 else 7) * _TAG
        return montag, montag + 6 * _TAG
    if z := _feiertage(t, heute):
        return z

    if m := re.fullmatch(r"(?:das )?(?:ganze )?(?:jahr )?(\d{4})", t):
        return date(int(m.group(1)), 1, 1), date(int(m.group(1)), 12, 31)
    if m := re.fullmatch(rf"(?:({_DIES})|({_NAECHST})|({_LETZT})) (woche|monat|jahr)", t):
        n = 0 if m.group(1) else 1 if m.group(2) else -1
        if m.group(4) == "woche":
            return (heute, _woche(heute, 0)[1]) if n == 0 else _woche(heute, n)
        if m.group(4) == "jahr":
            return date(heute.year + n, 1, 1), date(heute.year + n, 12, 31)
        i = heute.year * 12 + heute.month - 1 + n
        return _monat(i % 12 + 1, i // 12)
    if re.fullmatch(r"übernächste[rn]? woche", t):
        return _woche(heute, 2)
    if re.fullmatch(r"rest (?:der|dieser) woche", t):
        return heute, _woche(heute, 0)[1]
    if m := re.fullmatch(rf"(?:{_DIES} |({_NAECHST}) |({_LETZT}) )?wochenende", t):
        samstag = _woche(heute, 0)[0] + 5 * _TAG
        laeuft = heute.weekday() >= 5
        if m.group(2):
            samstag -= 7 * _TAG
        elif m.group(1) and (laeuft or m.group(1).startswith("nächst")):
            samstag += 7 * _TAG
        return max(samstag, heute) if laeuft and not m.group(1) and not m.group(2) else samstag, samstag + _TAG

    if m := re.fullmatch(r"(?:kw|kalenderwoche)\s*(\d{1,2})\W*(\d{4})?\W*", t):
        nr = int(m.group(1))
        try:
            if m.group(2):
                return _kw(nr, int(m.group(2)))
            moeglich = []
            for j in _jahre(heute):
                try:
                    moeglich.append(_kw(nr, j))
                except ValueError:                       # KW 53 gibt es nicht in jedem Jahr
                    continue
            return _naechstes(moeglich, heute)
        except (ValueError, _Unklar):
            raise WerkzeugFehler(f"Ungültige Kalenderwoche: {t.upper()}") from None

    if m := re.fullmatch(r"(?:(anfang|mitte|ende)\s+)?([a-zä]+)(?:\s+(\d{4}))?", t):
        if nr := _MONAT.get(m.group(2)):
            von, bis = (_monat(nr, int(m.group(3))) if m.group(3)
                        else _naechstes([_monat(nr, j) for j in _jahre(heute)], heute))
            return {"anfang": (von, von.replace(day=10)), "mitte": (von.replace(day=11), von.replace(day=20)),
                    "ende": (von.replace(day=21), bis)}.get(m.group(1), (von, bis))
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})", t):
        return _monat(int(m.group(2)), int(m.group(1)))

    if m := re.fullmatch(rf"(?:{_NAECHST} )(\d+|[a-zäöü]+) (tage|wochen)", t):
        n = int(m.group(1)) if m.group(1).isdigit() else _ZAHLWORT.get(m.group(1), 0)
        if n:
            return heute, heute + timedelta(days=n * (7 if m.group(2) == "wochen" else 1) - 1)
    if m := re.fullmatch(r"(\d+|[a-zäöü]+) (tag|woche)(?:en|n)?", t):                 # „in drei Tagen“, „in 2 Wochen“
        n = int(m.group(1)) if m.group(1).isdigit() else _ZAHLWORT.get(m.group(1), 0)
        if n:
            return (heute + n * _TAG,) * 2 if m.group(2) == "tag" else _woche(heute, n)

    tage = "|".join(_TAGE)
    if m := (re.fullmatch(rf"(?P<t>{tage}),? (?:in der )?(?P<n>über)?nächste[rn]? woche", t)
             or re.fullmatch(rf"(?P<n>über)?nächste[rn]? woche,? (?:am )?(?P<t>{tage})", t)):
        d = _woche(heute, 2 if m.group("n") else 1)[0] + _TAGE[m.group("t")] * _TAG
        return d, d
    if m := re.fullmatch(rf"(?:({_NAECHST})|({_LETZT})|{_DIES}) ({tage})", t):
        ziel = _TAGE[m.group(3)]
        d = (heute - ((heute.weekday() - ziel) % 7 or 7) * _TAG if m.group(2)
             else heute + (((ziel - heute.weekday()) % 7) or (7 if m.group(1) else 0)) * _TAG)
        return d, d

    # „24.12.“, „24. Dezember“, auch mit Wochentag davor; mit Jahr liest datum_lesen
    if m := re.fullmatch(rf"(?:(?:{tage}),?\s+)?(\d{{1,2}})\.\s*(?:(\d{{1,2}})\.?|([a-zä]+))", t):
        nr = int(m.group(2)) if m.group(2) else _MONAT.get(m.group(3), 0)
        moeglich = []
        for j in _jahre(heute):
            try:
                moeglich.append((date(j, nr, int(m.group(1))),) * 2)
            except ValueError:                           # 29.2. gibt es nicht in jedem Jahr
                continue
        if moeglich:
            return _naechstes(moeglich, heute)
    try:
        d = datum_lesen(t, heute)
        return d, d
    except WerkzeugFehler:
        pass
    # Tageszeit hinten weglassen: „morgen früh“, „Dienstag Abend“, „heute Nacht“
    if m := re.fullmatch(r"(.+?)\s*(?:früh|morgen|vormittag|mittag|nachmittag|abend|nacht)", t):
        return _einzeln(m.group(1), heute)
    raise _Unklar


def lesen(text: str, heute: date) -> tuple[date, date]:
    """Zeitangabe → (erster, letzter Tag), beide einschließlich. WerkzeugFehler, wenn sie nicht zu verstehen ist."""
    t = " ".join(str(text).lower().replace("_", " ").replace("naechst", "nächst").replace("uebermorgen", "übermorgen")
                 .replace("fuer", "für").split())
    t = t.strip("„“\"'!? ")
    if re.search(r"\d\.|\bzwischen\b", t) or re.fullmatch(rf"(?:am )?(?:{'|'.join(_TAGE)}) (?:und|oder) (?:am )?(?:{'|'.join(_TAGE)})", t):
        t = re.sub(r"\s+(?:und|oder)\s+(?:am\s+|dem\s+|den\s+)*", " bis ", t, count=1)   # „3. oder 10. Februar“: beide Tage und dazwischen
    try:
        teile = re.split(r"\s+bis(?:\s+zum|\s+einschließlich)?\s+|\s+[-–]\s+|–|(?<=\d\.)-(?=\d)|(?<=\d)/(?=\d{4}-)", t)
        if len(teile) == 2 and all(teile):
            links, rechts = teile
            ende = _einzeln(rechts, heute)
            links = re.sub(r"^(?:vom|von|zwischen|am)\s+(?:dem\s+)?", "", links)
            if re.fullmatch(r"\d{1,2}\.?", links):                       # „1. bis 14. Februar 2027“
                von = ende[0].replace(day=int(links.rstrip(".")))
            else:
                von = _einzeln(links, heute)[0]
                if not re.search(r"\d{4}", links) and re.search(r"\d{4}", rechts):    # Jahr steht nur hinten
                    for j in (ende[1].year, ende[1].year - 1):
                        if von.replace(year=j) <= ende[1]:
                            von = von.replace(year=j)
                            break
            bis = ende[1]
            if bis < von and not re.search(r"\d", rechts):               # „Montag bis Freitag“, gefragt am Dienstag
                bis += timedelta(weeks=1)
            elif bis < von and not re.search(r"\d{4}", rechts):          # „28.12. bis 3.1.“
                bis = bis.replace(year=bis.year + 1)
            if bis < von:
                raise _Unklar
            return von, bis
        if len(teile) > 1:
            raise _Unklar
        return _einzeln(t, heute)
    except (_Unklar, ValueError, OverflowError):
        raise WerkzeugFehler(f"Zeitangabe „{text}“ nicht verstanden. Schreibe sie so: {BEISPIELE}.") from None
