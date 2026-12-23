"""calendar_get: liest Termine aus den .ics-Dateien eines Kalenderordners (Radicale), auch wiederkehrende.

Gleiche Termine an Folgetagen sind zusammengefasst. Der Zeitraum ist ein Textfeld (_zeitbezug.py), und jeder Tag wird anhand von
Stichworten in Titel und Notiz fest als DIENST, FREI oder „nichts eingetragen“ ausgewiesen (_stichworte.py) – das
Modell muss das nicht mehr aus den Titeln schließen. Der Kalenderordner kommt aus der Config ([werkzeuge] kalender).
"""

from __future__ import annotations

import glob
import os
import re
from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import Kontext, WerkzeugFehler, parameter, werkzeug
from .. import regeln
from ..zeit import MONATE, WOCHENTAGE
from . import _stichworte, _zeitbezug
from ._feiertage import feiertag_lesen

ZONE = ZoneInfo("Europe/Berlin")


def _lokal(dt):
    if isinstance(dt, datetime) and dt.tzinfo is not None:
        return dt.astimezone(ZONE).replace(tzinfo=None)
    return dt


def _als_datum(x) -> date:
    return x.date() if isinstance(x, datetime) else x


def termine_lesen(ordner: str, von: date, bis: date) -> tuple[list[dict], int]:
    """Alle Termine zwischen von und bis (beide einschließlich). Rückgabe: (termine, übersprungene Dateien/Termine)."""
    from icalendar import Calendar
    import recurring_ical_events

    start = datetime.combine(von, datetime.min.time())
    ende = datetime.combine(bis, datetime.max.time().replace(microsecond=0))
    termine, gesehen, uebersprungen = [], set(), 0
    for datei in sorted(glob.glob(os.path.join(ordner, "**", "*.ics"), recursive=True)):
        try:
            with open(datei, encoding="utf-8", errors="replace") as f:
                ereignisse = recurring_ical_events.of(Calendar.from_ical(f.read())).between(start, ende)
        except Exception:
            uebersprungen += 1
            continue
        for e in ereignisse:
            try:
                beginn = _lokal(e.get("DTSTART").dt)
                schluss = _lokal(e.get("DTEND").dt) if e.get("DTEND") else None
                schluessel = f"{e.get('UID', datei)}:{beginn}"
                if schluessel in gesehen:
                    continue
                gesehen.add(schluessel)
                ganztags = not isinstance(beginn, datetime)
                letzter = None
                if schluss is not None:
                    letzter_tag = _als_datum(schluss)
                    if not isinstance(schluss, datetime) or schluss.time() == datetime.min.time():
                        letzter_tag -= timedelta(days=1)       # Ende ist exklusiv
                    if letzter_tag > _als_datum(beginn) and (ganztags or schluss - beginn >= timedelta(hours=24)):
                        letzter = letzter_tag
                termine.append({"titel": str(e.get("SUMMARY", "Kein Titel")), "beginn": beginn, "ende": schluss,
                                "ganztags": ganztags, "letzter_tag": letzter,
                                "details": str(e.get("DESCRIPTION", "") or ""), "ort": str(e.get("LOCATION", "") or "")})
            except Exception:
                uebersprungen += 1
    # Derselbe Termin mehrfach eingetragen (z. B. von einer Automation): einmal genügt, der mit der längsten Notiz.
    einmal: dict[tuple, dict] = {}
    for t in termine:
        schluessel = (t["titel"].strip().lower(), str(t["beginn"]), str(t["ende"]))
        if schluessel not in einmal or len(t["details"]) > len(einmal[schluessel]["details"]):
            einmal[schluessel] = t
    termine = sorted(einmal.values(), key=lambda t: (_als_datum(t["beginn"]), str(t["beginn"])))
    return termine, uebersprungen


def _tage(t: dict, von: date, bis: date) -> list[date]:
    erster = _als_datum(t["beginn"])
    letzter = t["letzter_tag"] or erster
    tag, tage = max(erster, von), []
    while tag <= min(letzter, bis):
        tage.append(tag)
        tag += timedelta(days=1)
    return tage or [erster]


def _spanne(a: date, b: date) -> str:
    if a == b:
        return f"{a.day}. {MONATE[a.month - 1]}"
    if a.month == b.month:
        return f"{a.day}.–{b.day}. {MONATE[a.month - 1]}"
    return f"{a.day}. {MONATE[a.month - 1]} – {b.day}. {MONATE[b.month - 1]}"


def _folgen(tage) -> str:
    """Tage als Text, Folgetage zusammengefasst: „Montag bis Mittwoch (21.–23. Dezember); Freitag, 25. Dezember“."""
    folgen: list[list[date]] = []
    for tag in sorted(tage):
        if folgen and (tag - folgen[-1][-1]).days == 1:
            folgen[-1].append(tag)
        else:
            folgen.append([tag])
    texte = []
    for f in folgen:
        a, b = WOCHENTAGE[f[0].weekday()], WOCHENTAGE[f[-1].weekday()]
        if len(f) >= 3:
            texte.append(f"{a} bis {b} ({_spanne(f[0], f[-1])})")
        elif len(f) == 2:
            texte.append(f"{a} und {b} ({_spanne(f[0], f[-1])})")
        else:
            texte.append(f"{a}, {_spanne(f[0], f[0])}")
    return "; ".join(texte)


def zusammenfassung(termine: list[dict], von: date, bis: date) -> str:
    """Gleiche Termine an Folgetagen zusammengefasst."""
    gruppen: dict[tuple, set] = {}
    for t in termine:
        if t["ganztags"]:
            zeit = "ganztägig"
        else:
            zeit = f"{t['beginn']:%H:%M}" + (f"–{t['ende']:%H:%M}" if isinstance(t["ende"], datetime) else "")
        gruppen.setdefault((t["titel"], zeit), set()).update(_tage(t, von, bis))
    return ("Zusammenfassung (feststehend — Wochentage genau so übernehmen): "
            + " | ".join(f"{titel} {zeit}: {_folgen(tage)}" for (titel, zeit), tage in gruppen.items()))


def tagesarten(termine: list[dict], von: date, bis: date, worte: dict) -> dict[date, tuple[str, str]]:
    """Tag → (Art, Grund). Arten in dieser Reihenfolge: dienst (geht immer vor), frei (eingetragen), regel (ohne
    Eintrag frei: Wochenende, Feiertag), andere (nur sonstige Termine), leer (Werktag ohne Eintrag)."""
    je_tag: dict[date, dict[str, list[str]]] = {}
    for t in termine:
        a = _stichworte.art(t, worte)
        for tag in _tage(t, von, bis):
            je_tag.setdefault(tag, {}).setdefault(a, []).append(t["titel"])
    aus = {}
    for tag in (von + timedelta(days=i) for i in range((bis - von).days + 1)):
        arten = je_tag.get(tag, {})
        if "dienst" in arten:
            aus[tag] = ("dienst", "")
        elif "frei" in arten:
            aus[tag] = ("frei", ", ".join(dict.fromkeys(arten["frei"])))
        elif grund := _stichworte.regel_frei(tag, worte):
            aus[tag] = ("regel", grund)
        else:
            aus[tag] = ("andere" if arten else "leer", "")
    return aus


def einteilung(termine: list[dict], von: date, bis: date, worte: dict) -> str:
    """Jeder Tag des Zeitraums: DIENST, FREI (mit Grund), nur andere Termine oder nichts eingetragen."""
    # Regel: kalender.einteilung
    gruppen: dict[tuple[str, str], list[date]] = {}
    for tag, (a, grund) in tagesarten(termine, von, bis, worte).items():
        gruppen.setdefault(("frei" if a == "regel" and grund != "Wochenende" else a, grund), []).append(tag)
    zeilen = ["Einteilung der Tage (feststehend):"]
    if tage := gruppen.get(("dienst", "")):
        zeilen.append(f"- DIENST: {_folgen(tage)}")
    if frei := {g: tage for (a, g), tage in gruppen.items() if a == "frei"}:
        zeilen.append("- FREI: " + "; ".join(f"{_folgen(tage)} ({g})" for g, tage in frei.items()))
    if tage := gruppen.get(("regel", "Wochenende")):
        zeilen.append(f"- FREI (Wochenende): {_folgen(tage)}" if len(tage) <= 4
                      else f"- FREI (Wochenende): alle {len(tage)} Samstage und Sonntage, die nicht oben stehen")
    if tage := gruppen.get(("andere", "")):
        zeilen.append(f"- Termine, aber weder Dienst noch frei eingetragen: {_folgen(tage)}")
    if tage := gruppen.get(("leer", "")):
        zeilen.append(f"- NICHTS EINGETRAGEN (weder Dienst noch frei): {_folgen(tage)}")
    return "\n".join(zeilen)


def einzelheiten(termine: list[dict]) -> str:
    """Notiz und Ort, gleiche nur einmal."""
    # Regel: kalender.notizen_einmal
    gruppen: dict[tuple, None] = {}
    for t in termine:
        if t["details"].strip() or t["ort"].strip():
            zeit = "" if t["ganztags"] else f" {t['beginn']:%H:%M}"
            gruppen[(t["titel"] + zeit, " ".join(t["details"].split())[:200], t["ort"].split("\n")[0].strip())] = None
    if not gruppen:
        return ""
    return "Einzelheiten (gelten für alle Tage dieses Termins):\n" + "\n".join(
        f"- {kopf}: " + "; ".join(x for x in (details, f"Ort: {ort}" if ort else "") if x) for kopf, details, ort in gruppen)


def neben_der_schicht(termine: list[dict], worte: dict) -> str:
    """Wann an Arbeitstagen Zeit bleibt."""
    zeilen: dict[str, None] = {}
    for t in termine:
        if t["ganztags"] or not isinstance(t["ende"], datetime) or _stichworte.art(t, worte) != "dienst":
            continue
        teile = []
        if t["beginn"].hour >= 10:
            teile.append(f"vormittags bis {t['beginn']:%H:%M}")
        if t["ende"].date() == t["beginn"].date() and t["ende"].hour < 19:
            teile.append(f"nachmittags ab {t['ende']:%H:%M}")
        if teile:
            zeilen[f"an Tagen mit {t['titel']} {' und '.join(teile)}"] = None
    return f"Zeit neben der Schicht: {'; '.join(zeilen)}." if zeilen else ""


MAX_ZEICHEN = 6000      # rund 3300 Tokens; ein Jahr mit Schichtplan braucht etwa die Hälfte
KURZ_TAGE = 31          # bis zu dieser Spanne: jeden Tag einteilen und ohne Suchtreffer alle Termine zeigen
VORAUS_TAGE = 365       # so weit sucht „Wann ist mein nächster …?“


def _je_monat(termine: list[dict]) -> str:
    """Nur noch die Anzahl je Titel und Monat – für Zeiträume, deren Zusammenfassung schon zu lang wäre."""
    monate: dict[tuple[int, int], Counter] = {}
    for t in termine:
        tag = _als_datum(t["beginn"])
        monate.setdefault((tag.year, tag.month), Counter())[t["titel"]] += 1
    return "Anzahl der Termine je Monat:\n" + "\n".join(
        f"- {MONATE[m - 1]} {j}: " + ", ".join(f"{titel} {n}×" for titel, n in zaehler.most_common(8))
        + (f" und {len(zaehler) - 8} weitere Titel" if len(zaehler) > 8 else "")
        for (j, m), zaehler in sorted(monate.items()))


def darstellen(kopf: str, termine: list[dict], von: date, bis: date, tage: str = "") -> str:
    """So ausführlich, wie es in MAX_ZEICHEN passt: Zusammenfassung mit Einzelheiten, nur Zusammenfassung, Anzahl je
    Monat."""
    # Regel: kalender.obergrenze
    kurz = "\n".join(t for t in (kopf, tage, zusammenfassung(termine, von, bis)) if t)
    voll = "\n".join(x for x in (kurz, einzelheiten(termine)) if x)
    if len(voll) <= MAX_ZEICHEN:
        return voll
    if len(kurz) <= MAX_ZEICHEN:
        return kurz + "\n(Einzelheiten weggelassen, der Zeitraum ist zu lang; für Uhrzeiten und Notizen kürzer fragen.)"
    lang = f"{kopf}\n{_je_monat(termine)}\nHinweis: Nur gezählt, der Zeitraum ist zu lang für einzelne Termine."
    return lang if len(lang) <= MAX_ZEICHEN else lang[:MAX_ZEICHEN].rsplit("\n", 1)[0] + "\n… (gekürzt)"


def _eintrag(t: dict) -> str:
    tag = _als_datum(t["beginn"])
    if t["ganztags"]:
        zeilen = [f"- {t['titel']}", f"  datum: {tag.isoformat()} ({WOCHENTAGE[tag.weekday()]}), ganztägig"]
        if t["letzter_tag"]:
            zeilen.append(f"  bis: {t['letzter_tag'].isoformat()}")
    else:
        zeilen = [f"- {t['titel']}", f"  beginn: {t['beginn']:%Y-%m-%d %H:%M} ({WOCHENTAGE[tag.weekday()]})"]
        if isinstance(t["ende"], datetime):
            zeilen.append(f"  ende: {t['ende']:%Y-%m-%d %H:%M}")
    if t["details"]:
        zeilen.append(f"  details: {t['details'][:100]}")
    if t["ort"]:
        zeilen.append(f"  ort: {t['ort'].splitlines()[0]}")
    return "\n".join(zeilen)


_SUCHE_FREI = re.compile(r"frei|freie?[rns]?|freie?[rns]? tage?|freizeit", re.I)
_SUCHE_DIENST = re.compile(r"dienst|arbeit|arbeiten|schicht|schichten|dienste", re.I)


def _filtern(termine: list[dict], suche: str, worte: dict) -> list[dict]:
    """„frei“ und „Dienst“ gehen über die Stichworte; alles andere über Titel und Notiz. „Christi Himmelfahrt“ findet
    auch einen Termin, der nur „Himmelfahrt“ heißt."""
    if _SUCHE_FREI.fullmatch(suche):
        return [t for t in termine if _stichworte.art(t, worte) == "frei"]
    klein = suche.lower()
    treffer = [t for t in termine if klein in f"{t['titel']}\n{t['details']}".lower()
               or (len(t["titel"].strip()) >= 4 and _stichworte.passt([t["titel"].strip().replace("*", "")], suche))]
    if _SUCHE_DIENST.fullmatch(suche):
        treffer = [t for t in termine if t in treffer or _stichworte.art(t, worte) == "dienst"]
    return treffer


def _naechster_freier_tag(alle: list[dict], heute: date, worte: dict) -> str:
    """Ab morgen: der nächste freie Tag und, falls das ein Wochenende ist, der nächste freie Werktag."""
    arten = tagesarten(alle, heute + timedelta(days=1), heute + timedelta(days=VORAUS_TAGE), worte)
    frei = [(tag, grund) for tag, (a, grund) in arten.items() if a in ("frei", "regel")]
    if not frei:
        return f"kein freier Tag in den nächsten {VORAUS_TAGE} Tagen."
    text = lambda x: f"{WOCHENTAGE[x[0].weekday()]}, {x[0].day}. {MONATE[x[0].month - 1]} {x[0].year} ({x[1]})"
    aus = f"nächster freier Tag ab morgen: {text(frei[0])}"
    if frei[0][0].weekday() >= 5 and (werktag := next((x for x in frei if x[0].weekday() < 5), None)):
        aus += f"; nächster freier Tag unter der Woche: {text(werktag)}"
    return aus + "."


def _naechste(alle: list[dict], suche: str, k: Kontext, worte: dict, anzahl: int = 3) -> str:
    """Die nächsten Termine zum Suchwort, ab jetzt."""
    treffer = [t for t in _filtern(alle, suche, worte)
               if t["ganztags"] or not isinstance(t["beginn"], datetime) or t["beginn"] >= k.jetzt.replace(tzinfo=None)
               or _als_datum(t["beginn"]) > k.heute]
    if not treffer:
        return f"Kein Termin mit „{suche}“ in den nächsten {VORAUS_TAGE} Tagen (ab {k.heute:%d.%m.%Y})."
    if len(treffer) <= 6:                # wenige Treffer: alle zeigen
        anzahl = len(treffer)
    abstand = max((_als_datum(treffer[0]["beginn"]) - k.heute).days, 0)
    wann = "heute" if abstand == 0 else "morgen" if abstand == 1 else f"in {abstand} Tagen"
    return "\n".join([f"Nächste Termine mit „{suche}“ (gesucht ab {k.heute:%d.%m.%Y}, {VORAUS_TAGE} Tage voraus): "
                      f"der nächste ist {wann}.", *(_eintrag(t) for t in treffer[:anzahl]),
                      # Regel: kalender.weitere_treffer
                      *([f"Danach stehen noch {len(treffer) - anzahl} weitere im Kalender, zuletzt am "
                         f"{_als_datum(treffer[-1]['beginn']):%d.%m.%Y}. Das ist also keine vollständige Liste."]
                        if len(treffer) > anzahl else [])])


@werkzeug("calendar_get",
          "Liest den Kalender des Nutzers: Termine, Schichten, Urlaub, freie Tage. Die Zeitangabe steht in 'zeitraum' so, wie "
          "der Nutzer sie nennt – das Werkzeug rechnet das Datum selbst aus. Kennt nur eingetragene Termine.",
          parameter({"zeitraum": {"type": ["string", "null"], "description":
                                  "Zeitangabe in Worten, z. B. 'heute', 'Dienstag', 'diese Woche', 'nächste Woche', "
                                  "'Wochenende', 'KW 44', 'Februar 2027', '24.12.2026', '1.2. bis 14.2.', 'Ostermontag', "
                                  "'2027'. Leer nur, wenn die Frage keine Zeit nennt"},
                     "suche": {"type": ["string", "null"], "description":
                               "Nur wenn nach bestimmten Terminen gefragt ist: Wort aus Titel oder Notiz, z. B. 'Früh', "
                               "'Zahnarzt', 'Urlaub', oder 'frei' / 'Dienst'. 'Mein nächster Frühdienst' oder 'das nächste "
                               "Mal frei' heißt NICHT 'nächste Woche': dann zeitraum leer lassen (suche='Früh')"}}),
          verfuegbar=lambda c: bool(c.werkzeuge.kalender))
def calendar_get(args: dict, k: Kontext) -> dict:
    ordner = k.config.werkzeuge.kalender if k.config else ""
    if not ordner or not os.path.isdir(ordner):
        raise WerkzeugFehler(f"Kalenderordner nicht gefunden: {ordner or '(nicht eingestellt)'}")
    suche = " ".join(str(args.get("suche") or "").split())
    angabe = str(args.get("zeitraum") or "").strip()
    if suche and not angabe and feiertag_lesen(suche, k.heute):      # „Ostermontag“ als Suchwort meint den Tag
        angabe, suche = suche, ""
    worte = _stichworte.laden(k.config)
    nachtrag = ""
    von, bis = _zeitbezug.lesen(angabe, k.heute) if angabe else (k.heute, k.heute + timedelta(days=13))
    if suche and (bis - von).days < KURZ_TAGE and bis >= k.heute:
        # Regel: kalender.naechste_treffer
        voraus, _ = termine_lesen(ordner, k.heute, k.heute + timedelta(days=VORAUS_TAGE))
        if _SUCHE_FREI.fullmatch(suche):
            nachtrag = _naechster_freier_tag(voraus, k.heute, worte)
        else:
            nachtrag = _naechste(voraus, suche, k, worte)
            if not angabe:
                return {"text": nachtrag}
    alle, uebersprungen = termine_lesen(ordner, von, bis)
    lang = (bis - von).days >= KURZ_TAGE
    termine, vorbemerkung = alle, ""
    if suche and (lang or not _SUCHE_FREI.fullmatch(suche)):         # sonst beantwortet die Einteilung die Frage
        termine = _filtern(alle, suche, worte)
        if not termine and alle and not lang:
            # Regel: kalender.suche_ohne_treffer
            termine, vorbemerkung = alle, f"Kein Termin enthält „{suche}“ – hier alle Termine im Zeitraum:\n"
    hinweis = (f"\nHinweis: {uebersprungen} Kalenderdatei(en)/Termin(e) waren nicht lesbar – die Liste kann "
               "unvollständig sein.") if uebersprungen else ""
    zeitraum_text = f"{WOCHENTAGE[von.weekday()]}, {von:%d.%m.%Y}" + (
        f" bis {WOCHENTAGE[bis.weekday()]}, {bis:%d.%m.%Y}" if bis != von else "")
    if nachtrag:
        hinweis = f"\nUnabhängig vom Zeitraum – {nachtrag}{hinweis}"
    if not termine:
        was = f"Kein Termin mit „{suche}“" if suche and alle else "Keine Termine"
        tage = "" if lang else "\n" + einteilung(alle, von, bis, worte)
        if lang or "NICHTS EINGETRAGEN" in tage:
            tage += "\nNichts eingetragen heißt nur, dass im Kalender nichts steht, nicht dass der Tag frei ist."
        return {"text": f"{was} eingetragen: {zeitraum_text}.{tage}{hinweis}"}
    # Regel: kalender.neben_der_schicht
    neben = neben_der_schicht(alle, worte) if regeln.aktiv(k.config, "kalender.neben_der_schicht") else ""
    tage = "" if lang else "\n".join(t for t in (einteilung(alle, von, bis, worte), neben) if t)
    kopf = f"{vorbemerkung}Termine {zeitraum_text} — GENAU {len(termine)} Termin(e), nicht mehr:"
    return {"text": darstellen(kopf, termine, von, bis, tage) + hinweis}
