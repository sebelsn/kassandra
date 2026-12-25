"""Datums-Werkzeuge: date_diff, date_info, date_next_weekday, date_week_range.

„heute“ kommt aus dem Kontext (Zeit der Mail), nicht aus date.today().
"""

from __future__ import annotations

import re

from datetime import date, datetime, timedelta

from . import Kontext, WerkzeugFehler, parameter, werkzeug
from ._feiertage import feiertag_lesen
from ..zeit import MONATE, WOCHENTAGE

_WOCHENTAG_NR = {"montag": 0, "dienstag": 1, "mittwoch": 2, "donnerstag": 3,
                 "freitag": 4, "samstag": 5, "sonnabend": 5, "sonntag": 6}


def datum_lesen(text, heute: date | None = None) -> date:
    """ISO (2026-12-24), deutsch (24.12.2026, 24.12.26, 24.12.), heute/morgen/übermorgen/gestern,
    ein Wochentag („Dienstag“, „am Dienstag“ = der nächste Dienstag; ist heute Dienstag, dann heute)
    oder ein Feiertag („Ostern“, „Pfingstmontag 2027“, „Heiligabend“; ohne Jahr der nächste ab heute)."""
    t = str(text).strip()
    feiertag = feiertag_lesen(t, heute)
    if feiertag is not None:
        return feiertag
    relativ = {"heute": 0, "morgen": 1, "übermorgen": 2, "uebermorgen": 2, "gestern": -1, "vorgestern": -2}
    wort = t.lower().removeprefix("am ").strip()
    if heute is not None and wort in relativ:
        return heute + timedelta(days=relativ[wort])
    tage = [w.lower() for w in WOCHENTAGE]
    if heute is not None and wort in tage:
        return heute + timedelta(days=(tage.index(wort) - heute.weekday()) % 7)
    # „Sonntag, 20. Dezember 2026“ oder „20. Dezember 2026“ (so steht die Systemzeit im Prompt)
    m = re.fullmatch(r"(?:[a-zäöü]+,\s*)?(\d{1,2})\.\s*([a-zäöü]+)\s+(\d{4})", wort)
    monate = [x.lower() for x in MONATE]
    if m and m.group(2) in monate:
        try:
            return date(int(m.group(3)), monate.index(m.group(2)) + 1, int(m.group(1)))
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(t[:10]).date()
    except ValueError:
        pass
    for format_ in ("%d.%m.%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(t, format_).date()
        except ValueError:
            continue
    if heute is not None:                       # „24.12.“ ohne Jahr: dieses Jahr
        try:
            d = datetime.strptime(t.rstrip(".") + f".{heute.year}", "%d.%m.%Y").date()
            return d
        except ValueError:
            pass
    raise WerkzeugFehler(f"„{t}“ ist kein Datum (erwartet z. B. 2026-12-24, einen Wochentag oder einen Feiertag "
                         f"wie „Ostern“)")


def _lang(d: date) -> str:
    return f"{WOCHENTAGE[d.weekday()]}, {d.day}. {MONATE[d.month - 1]} {d.year}"


def _zerlegen(frueher: date, spaeter: date) -> tuple[int, int, int]:
    """Jahre, Monate, Tage nach echten Kalendergrenzen (ohne dateutil)."""
    jahre = spaeter.year - frueher.year
    monate = spaeter.month - frueher.month
    tage = spaeter.day - frueher.day
    if tage < 0:
        monate -= 1
        vormonat = (spaeter.replace(day=1) - timedelta(days=1))
        tage += vormonat.day
    if monate < 0:
        jahre -= 1
        monate += 12
    return jahre, monate, tage


@werkzeug("date_diff",
          "Berechnet die Differenz zwischen zwei Daten in Tagen, Monaten und Jahren.",
          parameter({"date1": {"type": "string", "description": "Startdatum: 'heute', wenn nur 'bis …' gefragt ist, sonst YYYY-MM-DD, ein Wochentag wie 'Dienstag' "
                                                              "oder ein Feiertag wie 'Ostern'"},
                     "date2": {"type": ["string", "null"], "description": "Enddatum im Format YYYY-MM-DD oder ein Feiertag "
                                                                         "(leer = heute). Feiertage mit genau dem Wort aus der Frage übergeben ('Ostern 2028', 'Heiligabend') – bewegliche Feiertage NIE selbst ausrechnen"}},
                    ["date1", "date2"]))
def date_diff(args: dict, k: Kontext) -> dict:
    if not args.get("date1"):
        raise WerkzeugFehler("date1 fehlt")
    d1 = datum_lesen(args["date1"], k.heute)
    d2 = datum_lesen(args["date2"], k.heute) if args.get("date2") else k.heute
    tage = abs((d2 - d1).days)
    frueher, spaeter = sorted((d1, d2))
    j, m, t = _zerlegen(frueher, spaeter)
    feiertage = [f"{args[n]} = {_lang(d)}" for n, d in (("date1", d1), ("date2", d2))
                 if args.get(n) and feiertag_lesen(args[n], k.heute) is not None]
    wochen, rest = divmod(tage, 7)       # Regel: datum.wochen_und_tage
    in_wochen = f"{wochen} {'Woche' if wochen == 1 else 'Wochen'}" + (f" und {rest} {'Tag' if rest == 1 else 'Tage'}" if rest else "")
    return {"text": f"{tage} Tage = " + (f"{in_wochen} = " if wochen else "") + f"{j} Jahre, {m} Monate, {t} Tage "
                    f"(von {frueher:%d.%m.%Y} bis {spaeter:%d.%m.%Y})"
                    + (f"; {'; '.join(feiertage)}" if feiertage else ""),
            "wert": tage, "einheit": "Tage"}


@werkzeug("date_info",
          "Gibt Informationen über ein Datum zurück: Wochentag, Kalenderwoche, Tag des Jahres. "
          "Sagt auch, auf welches Datum ein Feiertag fällt ('Wann ist Fronleichnam?').",
          parameter({"date": {"type": ["string", "null"], "description": "Datum im Format YYYY-MM-DD oder ein Feiertag "
                                                                       "(leer = heute). Feiertage mit genau dem Wort aus der Frage übergeben ('Ostern 2028', 'Heiligabend') – bewegliche Feiertage NIE selbst ausrechnen"}}))
def date_info(args: dict, k: Kontext) -> dict:
    d = datum_lesen(args["date"], k.heute) if args.get("date") else k.heute
    kw_jahr, kw, _ = d.isocalendar()
    kw_text = f"KW {kw}" if kw_jahr == d.year else f"KW {kw} des Jahres {kw_jahr}"
    return {"text": f"{_lang(d)}, {kw_text}, Tag {d.timetuple().tm_yday} des Jahres"}


@werkzeug("date_next_weekday",
          "Berechnet das Datum eines Wochentags. weeks_ahead legt die Kalenderwoche fest: "
          "0 oder leer = der nächste solche Wochentag ab morgen ('nächsten Montag', 'kommenden Freitag'); "
          "1 = dieser Wochentag in der NÄCHSTEN Kalenderwoche ('Freitag nächste Woche'); "
          "2 = in der übernächsten Kalenderwoche ('Mittwoch in zwei Wochen'); 3 = in drei Wochen usw. "
          "Eine Kalenderwoche läuft von Montag bis Sonntag.",
          parameter({"weekday": {"type": "string", "description": "Wochentag auf Deutsch: montag, dienstag, mittwoch, "
                                                                   "donnerstag, freitag, samstag (auch sonnabend), sonntag"},
                     "weeks_ahead": {"type": ["integer", "null"], "description": "0/leer = nächster solcher Wochentag "
                                     "ab morgen, 1 = nächste Kalenderwoche, 2 = übernächste Kalenderwoche, …"}},
                    ["weekday", "weeks_ahead"]))
def date_next_weekday(args: dict, k: Kontext) -> dict:
    name = str(args.get("weekday") or "").lower().strip().rstrip(".,!?")
    if name not in _WOCHENTAG_NR:
        raise WerkzeugFehler(f"Unbekannter Wochentag: „{name}“")
    wochen = args.get("weeks_ahead")
    if wochen is None and args.get("next_week") in (True, "true"):    # alte Schreibweise
        wochen = 1
    wochen = int(wochen or 0)
    if not 0 <= wochen <= 52:
        raise WerkzeugFehler(f"weeks_ahead {wochen} ist nicht sinnvoll (0 bis 52)")
    heute, ziel = k.heute, _WOCHENTAG_NR[name]
    if wochen:
        montag_dieser_woche = heute - timedelta(days=heute.weekday())
        abstand = (montag_dieser_woche + timedelta(weeks=wochen, days=ziel) - heute).days
    else:
        abstand = (ziel - heute.weekday()) % 7 or 7
    d = heute + timedelta(days=abstand)
    return {"text": f"{_lang(d)} ({d.isoformat()}), in {abstand} Tagen"}


@werkzeug("date_week_range",
          "Liefert Anfang UND Ende (Montag bis Sonntag) von 'diese_woche' oder 'naechste_woche' in EINEM Aufruf. "
          "Nutze dieses Tool statt date_next_weekday, wenn nach dem GESAMTEN Zeitraum einer Woche gefragt wird "
          "(\"wann beginnt/endet die Woche\", \"diese/nächste Woche\") — niemals selbst berechnen, wann eine Woche endet.",
          parameter({"period": {"type": "string", "enum": ["diese_woche", "naechste_woche"],
                                "description": "Welche Woche gemeint ist"}}))
def date_week_range(args: dict, k: Kontext) -> dict:
    zeitraum = str(args.get("period") or "").lower().strip()
    if zeitraum not in ("diese_woche", "naechste_woche"):
        raise WerkzeugFehler(f"Ungültiger Zeitraum: „{zeitraum}“ (diese_woche oder naechste_woche)")
    montag = k.heute - timedelta(days=k.heute.weekday())
    if zeitraum == "naechste_woche":
        montag += timedelta(days=7)
    sonntag = montag + timedelta(days=6)
    kw = montag.isocalendar()[1]
    return {"text": f"KW {kw}: {_lang(montag)} ({montag.isoformat()}) bis {_lang(sonntag)} ({sonntag.isoformat()})"}
