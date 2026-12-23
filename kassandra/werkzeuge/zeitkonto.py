"""zeitkonto: Überstunden aus dem Kalender ausrechnen. „Wann kann ich wieder einen Tag abbummeln?“

Kontostand und Wochenstunden stehen in zeitkonto.txt neben kassandra.toml (wird bei jeder Frage neu gelesen, Vorlage
zeitkonto.beispiel.txt). Alles andere kommt aus dem Kalender, nach den Regeln des Nutzers:
- Schicht an einem Werktag: Nettozeit minus Tagessoll. Bei Krankheit bleibt die Schicht stehen und zählt genauso.
- Schicht am Wochenende oder Feiertag: die ganze Nettozeit.
- Abbummeln: minus Tagessoll. Urlaub, Feiertag, sonst frei, leere Tage: null.
- Nachholtag: Der freie Freitag nach Himmelfahrt zählt null, der Samstag, an dem er nachgeholt wird, wie ein normaler
  Arbeitstag (Nettozeit minus Tagessoll).
Welche Wörter Abbummeln und Nachholtage kennzeichnen, steht in kalender-stichworte.txt.
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from . import Kontext, WerkzeugFehler, parameter, werkzeug
from .. import regeln
from ..zeit import MONATE, WOCHENTAGE
from . import _stichworte, _zeitbezug
from ._feiertage import gesetzlicher_feiertag
from .kalender import _als_datum as als_datum
from .kalender import VORAUS_TAGE, _folgen, _tage, tagesarten, termine_lesen

DATEI = "zeitkonto.txt"
_TAG = timedelta(days=1)


@dataclass
class Angaben:
    wochenstunden: int | None = None        # alle Zeiten in Minuten
    arbeitstage: int = 5
    stand: int | None = None
    stand_am: date | None = None            # der Stand gilt am Ende dieses Tages

    @property
    def soll(self) -> int:
        return round(self.wochenstunden / self.arbeitstage)


def minuten_lesen(text: str) -> int | None:
    """„12:30“, „12 h 30“, „8h05“, „12,5“, „-3:15“, „35“ → Minuten."""
    t = text.strip().lower().replace("−", "-").replace("–", "-")
    if m := re.fullmatch(r"([+-]?)\s*(\d+)\s*(?::|h|std\.?|stunden?)\s*(?:(\d{1,2})\s*(?:min\.?|minuten?|m)?)?", t):
        if int(m.group(3) or 0) > 59:
            return None
        wert = int(m.group(2)) * 60 + int(m.group(3) or 0)
    elif m := re.fullmatch(r"([+-]?)\s*(\d+(?:[.,]\d+)?)\s*(?:h|std\.?|stunden?)?", t):
        wert = round(float(m.group(2).replace(",", ".")) * 60)
    else:
        return None
    return -wert if m.group(1) == "-" else wert


def dauer(minuten: int) -> str:
    h, m = divmod(abs(minuten), 60)
    teile = ([f"{h} {'Stunde' if h == 1 else 'Stunden'}"] if h or not m else []) + (
        [f"{m} {'Minute' if m == 1 else 'Minuten'}"] if m else [])
    return ("minus " if minuten < 0 else "") + " ".join(teile)


def pfad(config) -> Path | None:
    datei = getattr(config, "datei", None)
    return Path(datei).parent / DATEI if datei else None


def zerlegen(text: str) -> tuple[Angaben, list[str]]:
    """(Angaben, Meldungen zu Zeilen, die nicht passen)."""
    a, meldungen = Angaben(), []
    for nr, zeile in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        z = zeile.split("#", 1)[0].strip()
        if not z:
            continue
        name, _, wert = (x.strip() for x in z.partition(":"))
        name, ok = name.lower(), True
        if name == "wochenstunden":
            a.wochenstunden = minuten_lesen(wert)
            ok = bool(a.wochenstunden and 0 < a.wochenstunden <= 60 * 60)
            a.wochenstunden = a.wochenstunden if ok else None
        elif name == "arbeitstage":
            ok = wert.isdigit() and 1 <= int(wert) <= 7
            a.arbeitstage = int(wert) if ok else 5
        elif name == "stand":
            if not wert:
                continue
            m = re.fullmatch(r"(.+?)\s+(?:am|vom)\s+(\d{1,2})\.(\d{1,2})\.(\d{4})", wert)
            try:
                tag = date(int(m.group(4)), int(m.group(3)), int(m.group(2))) if m else None
            except ValueError:
                tag = None
            minuten = minuten_lesen(m.group(1)) if m else None
            ok = tag is not None and minuten is not None
            if ok:
                a.stand, a.stand_am = minuten, tag
        else:
            meldungen.append(f"Zeile {nr}: „{name}“ kenne ich nicht (nur Wochenstunden, Arbeitstage, Stand)")
            continue
        if not ok:
            meldungen.append(f"Zeile {nr}: „{z}“ nicht verstanden. So: „Wochenstunden: 35“, „Arbeitstage: 5“, "
                             "„Stand: 12:30 am 22.12.2026“")
    return a, meldungen


def laden(config) -> tuple[Angaben, list[str]]:
    p = pfad(config)
    if p is None or not p.is_file():
        return Angaben(), []
    try:
        return zerlegen(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        return Angaben(), [f"{p} nicht lesbar: {e}"]


def netto(t: dict) -> int | None:
    """Nettozeit einer Schicht: „Netto: 8h05“ aus der Notiz, sonst Beginn bis Ende ohne 30 Minuten Pause."""
    if m := re.search(r"\bnetto\s*:?\s*(\d+\s*(?:h|:)\s*\d{0,2}|\d+(?:[.,]\d+)?)", t["details"], re.I):
        if (wert := minuten_lesen(m.group(1))) is not None:
            return wert
    if t["ganztags"] or not isinstance(t["ende"], datetime):
        return None
    brutto = round((t["ende"] - t["beginn"]).total_seconds() / 60)
    return brutto - 30 if brutto > 6 * 60 else brutto


@dataclass
class Plan:
    buchung: dict[date, int] = field(default_factory=dict)       # Veränderung des Kontos je Tag
    dienst: set[date] = field(default_factory=set)
    leer: set[date] = field(default_factory=set)                 # Werktage ohne Schicht und ohne „frei“
    abbummeln: list[date] = field(default_factory=list)
    ohne_zeit: list[date] = field(default_factory=list)          # Dienst ohne erkennbare Dauer
    doppelt: list[date] = field(default_factory=list)            # Schicht und Abbummeln/Urlaub am selben Tag
    anders: dict[date, tuple[str, int]] = field(default_factory=dict)   # Werktage mit anderem Plus: (Titel, Netto)
    plus: int = 0                                                # übliches Plus an einem normalen Arbeitstag


def planen(termine: list[dict], von: date, bis: date, worte: dict, soll: int) -> Plan:
    p, je_tag, plus = Plan(), {}, Counter()
    for t in termine:
        for tag in _tage(t, von, bis):
            je_tag.setdefault(tag, []).append(t)
    for tag, (art, _) in tagesarten(termine, von, bis, worte).items():
        eintraege = je_tag.get(tag, [])
        werktag = tag.weekday() < 5 and not gesetzlicher_feiertag(tag)
        trifft = lambda abschnitt: any(_stichworte.passt(worte[abschnitt], f"{t['titel']}\n{t['details']}") for t in eintraege)
        nachholtag = trifft("nachholtag")
        if art == "dienst":
            p.dienst.add(tag)
            schichten = [t for t in eintraege if _stichworte.art(t, worte) == "dienst"]
            zeiten = [n for t in schichten if (n := netto(t)) is not None]
            if werktag and any(_stichworte.art(t, worte) == "frei" for t in eintraege):
                p.doppelt.append(tag)
            if not zeiten:
                p.ohne_zeit.append(tag)
            elif werktag or nachholtag:
                p.buchung[tag] = max(zeiten) - soll
                plus[p.buchung[tag]] += 1
                p.anders[tag] = (schichten[0]["titel"], max(zeiten))
            else:
                p.buchung[tag] = max(zeiten)
        elif werktag and not nachholtag and trifft("abbummeln"):
            p.buchung[tag] = -soll
            p.abbummeln.append(tag)
        elif werktag and art in ("leer", "andere"):
            p.leer.add(tag)
    p.plus = plus.most_common(1)[0][0] if plus else 0
    p.anders = {tag: x for tag, x in p.anders.items() if p.buchung[tag] != p.plus}
    return p


def _tagtext(d: date) -> str:
    return f"{WOCHENTAGE[d.weekday()]}, {d.day}. {MONATE[d.month - 1]} {d.year}"


def _anzahl(n: int, eins: str, viele: str) -> str:
    return f"{n} {eins if n == 1 else viele}"


def _liste(tage: list[date]) -> str:
    return ", ".join(f"{d.day}.{d.month}.{d.year}" for d in tage[:6]) + (f" und {len(tage) - 6} weitere" if len(tage) > 6 else "")


@werkzeug("zeitkonto",
          "Überstunden und Zeitkonto des Nutzers: heutiger Stand, wann genug für freie Tage zusammen ist (Abbummeln), wie viele "
          "Arbeitstage das dauert, Stand an einem späteren Tag. Rechnet mit den Schichten aus dem Kalender.",
          parameter({"tage_frei": {"type": ["integer", "null"], "description":
                                   "So viele Tage möchte der Nutzer abbummeln. Leer, wenn er keine Zahl nennt (dann 1)"},
                     "zeitpunkt": {"type": ["string", "null"], "description":
                                   "Nur wenn nach dem Stand an einem anderen Tag als heute gefragt ist: die Zeitangabe in "
                                   "Worten, z. B. 'Ende Februar', 'Ostern', '15.4.2027'. Sonst leer"},
                     "frei_zeitraum": {"type": ["string", "null"], "description":
                                       "Wenn der Nutzer in einem bestimmten Zeitraum frei haben möchte: der Zeitraum in Worten, "
                                       "z. B. '1.3. bis 5.3.', 'KW 12', 'Woche nach Pfingsten'. Wie viele Arbeitstage das sind, "
                                       "zählt das Werkzeug; tage_frei und zeitpunkt bleiben dann leer. Sonst leer"},
                     "stand": {"type": ["string", "null"], "description":
                               "Nur wenn der Nutzer seinen Kontostand selbst nennt: Stunden und Minuten, z. B. '18:45'. "
                               "NIE schätzen, sonst leer"}}),
          verfuegbar=lambda c: bool(c.werkzeuge.kalender))
def zeitkonto(args: dict, k: Kontext) -> dict:
    ordner = k.config.werkzeuge.kalender if k.config else ""
    if not ordner or not os.path.isdir(ordner):
        raise WerkzeugFehler(f"Kalenderordner nicht gefunden: {ordner or '(nicht eingestellt)'}")
    a, meldungen = laden(k.config)
    if not a.wochenstunden:
        raise WerkzeugFehler(f"Die Wochenstunden sind nicht hinterlegt. Der Nutzer trägt sie in {DATEI} ein.")
    try:
        frei = max(1, min(int(args.get("tage_frei") or 1), 60))
    except (TypeError, ValueError):
        frei = 1
    genannt = str(args.get("stand") or "").strip()
    if genannt:                      # „Ich habe 18 Stunden 45“ in der Mail: gilt für diese Antwort, gespeichert wird nichts
        if (wert := minuten_lesen(genannt)) is None:
            raise WerkzeugFehler(f"Kontostand „{genannt}“ nicht verstanden. Schreibe ihn so: '18:45'.")
        a.stand, a.stand_am = wert, k.heute
    heute, worte, soll = k.heute, _stichworte.laden(k.config), a.soll
    ziel = _zeitbezug.lesen(str(args["zeitpunkt"]), heute)[1] if str(args.get("zeitpunkt") or "").strip() else None
    ziel = None if ziel == heute else ziel
    wunsch = _zeitbezug.lesen(str(args["frei_zeitraum"]), heute) if str(args.get("frei_zeitraum") or "").strip() else None
    if wunsch and wunsch[0] <= heute:
        wunsch = (heute + _TAG, wunsch[1]) if wunsch[1] > heute else None
    if wunsch:
        ziel = None
    if a.stand is not None and a.stand_am > heute:
        raise WerkzeugFehler(f"Der Kontostand in {DATEI} hat ein Datum in der Zukunft ({a.stand_am:%d.%m.%Y}).")
    if ziel and a.stand is not None and ziel < a.stand_am:
        raise WerkzeugFehler(f"Der Kontostand ist erst ab {a.stand_am:%d.%m.%Y} bekannt.")
    horizont = heute + timedelta(days=VORAUS_TAGE)
    if (ziel or (wunsch and wunsch[1]) or heute) > horizont:
        raise WerkzeugFehler(f"So weit reicht die Rechnung nicht, höchstens bis {horizont:%d.%m.%Y}.")

    von = a.stand_am + _TAG if a.stand is not None else heute
    termine, unlesbar = termine_lesen(ordner, min(von, heute), horizont)
    p = planen(termine, min(von, heute), horizont, worte, soll)
    bedarf = frei * soll
    was = f"{_anzahl(frei, 'freien Tag', 'freie Tage')} ({dauer(bedarf)})"
    zeilen = []
    if p.plus > 0:
        n = math.ceil(bedarf / p.plus)
        regel = (f"Jeder normale Arbeitstag bringt {dauer(p.plus)} (Schicht {dauer(p.plus + soll)} netto, Soll {dauer(soll)}).")
        von_null = (f"Bei null angefangen sind das {_anzahl(n, 'Arbeitstag', 'Arbeitstage')} für {was}.")
    else:
        regel = f"Ein freier Tag kostet {dauer(soll)}. Im Kalender steht keine Schicht, aus der sich das Plus je Tag ergibt."
        von_null = ""
    noetig, kosten = [], 0
    if wunsch:
        tage = [wunsch[0] + i * _TAG for i in range((wunsch[1] - wunsch[0]).days + 1)]
        werktage = [d for d in tage if d.weekday() < 5 and not gesetzlicher_feiertag(d)]
        noetig = [d for d in werktage if d in p.dienst or d in p.leer]
        schon_frei = [d for d in werktage if d not in noetig]
        kosten = len(noetig) * soll
        zeilen.append(f"Frei von {_tagtext(wunsch[0])} bis {_tagtext(wunsch[1])}: dafür nötig "
                      + (f"{_anzahl(len(noetig), 'Abbummeltag', 'Abbummeltage')} = {dauer(kosten)}, {_folgen(noetig)}." if noetig
                         else "kein Abbummeltag.")
                      + " Wochenenden und Feiertage kosten nichts."
                      + (f" Schon frei eingetragen: {_folgen(schon_frei)}." if schon_frei else ""))
    if a.stand is None:
        if meldungen:
            zeilen.append(f"Hinweis: In {DATEI} ist eine Zeile nicht lesbar. {meldungen[0]}")
        zeilen += ["Der aktuelle Kontostand ist nicht hinterlegt, deshalb gibt es kein Datum, nur die allgemeine Rechnung. "
                   "Der Nutzer kann ihn in seiner Frage nennen (mit den Stunden) oder dauerhaft in zeitkonto.txt eintragen.", regel, von_null]
        return {"text": "\n".join(z for z in zeilen if z)}

    # Eine Schicht von heute zählt erst, wenn sie vorbei ist.
    heute_vorbei = all(not isinstance(t["ende"], datetime) or t["ende"] <= k.jetzt.replace(tzinfo=None)
                       for t in termine if not t["ganztags"] and heute in _tage(t, heute, heute)
                       and _stichworte.art(t, worte) == "dienst")
    jetzt_bis = heute if heute_vorbei else heute - _TAG
    stand, verlauf, tag = a.stand, {}, a.stand_am
    verlauf[tag] = stand
    while tag < horizont:
        tag += _TAG
        stand += p.buchung.get(tag, 0)
        verlauf[tag] = stand
    jetzt_bis = max(jetzt_bis, a.stand_am)
    jetzt = verlauf[jetzt_bis]
    zeilen.append(f"Zeitkonto heute: {dauer(jetzt)}" + (
        "." if a.stand_am >= jetzt_bis else f" (gerechnet ab dem Stand {dauer(a.stand)} vom {a.stand_am:%d.%m.%Y})."))
    bis = horizont
    if wunsch:
        vorabend = max(wunsch[0] - _TAG, jetzt_bis)
        rest = verlauf[vorabend] - kosten
        # Es muss auch für später eingetragene Abbummeltage reichen; die Schichten im Wunschzeitraum fallen weg.
        neu, tief = verlauf[vorabend], rest
        for d in (vorabend + i * _TAG for i in range(1, (horizont - vorabend).days + 1)):
            neu += -soll if d in noetig else p.buchung.get(d, 0)
            tief = min(tief, neu)
        zeilen.append(f"Am Abend vorher stehen {dauer(verlauf[vorabend])} auf dem Konto. "
                      + (f"Das reicht, danach bleiben {dauer(rest)}." if rest >= 0 else f"Das reicht nicht, es fehlen {dauer(-rest)}.")
                      + (" Für später schon eingetragene Abbummeltage wird es dann aber zu knapp." if rest >= 0 > tief else ""))
        if regeln.aktiv(k.config, "zeitkonto.nur_vorabend"):          # Regel: zeitkonto.nur_vorabend
            zeilen = [z for z in zeilen if not z.startswith("Zeitkonto heute")]
        if regeln.aktiv(k.config, "zeitkonto.urteil_zuerst"):         # Regel: zeitkonto.urteil_zuerst
            zeilen.insert(0, "Ergebnis: " + ("JA, das Zeitkonto reicht. Damit ist der ganze Zeitraum durchgehend frei."
                                             if rest >= 0 else "NEIN, das Zeitkonto reicht nicht für den ganzen Zeitraum."))
        bis = vorabend if rest < 0 else jetzt_bis          # reicht es ohnehin, sind leere Tage davor ohne Belang
    elif ziel:
        zeilen.append(f"Zeitkonto am {_tagtext(ziel)}: {dauer(verlauf[ziel])}, wenn alles so läuft, wie es im Kalender steht."
                      + (f" Das reicht für {_anzahl(verlauf[ziel] // soll, 'freien Tag', 'freie Tage')} zu je {dauer(soll)}."
                         if verlauf[ziel] >= soll else ""))
        if ziel > jetzt_bis:
            zeilen.append(f"Bis dahin {_anzahl(sum(jetzt_bis < d <= ziel for d in p.dienst), 'eingetragener Arbeitstag', 'eingetragene Arbeitstage')}.")
        bis = ziel
    else:
        # Verfügbar ist nur, was auch nach allen schon eingetragenen Abbummeltagen übrig bleibt.
        verfuegbar, kleinster, tag = {}, verlauf[horizont], horizont
        while tag >= jetzt_bis:
            kleinster = min(kleinster, verlauf[tag])
            verfuegbar[tag] = kleinster
            tag -= _TAG
        erster = next((d for d in sorted(verfuegbar) if verfuegbar[d] >= bedarf), None)
        geplant = [d for d in p.abbummeln if d > jetzt_bis]
        if geplant:
            zeilen.append(f"Schon zum Abbummeln eingetragen und hier abgezogen: {_anzahl(len(geplant), 'Tag', 'Tage')} = "
                          f"{dauer(len(geplant) * soll)}, {_folgen(geplant)}.")
            tief = min((d for d in verlauf if jetzt_bis < d <= geplant[-1]), key=lambda d: verlauf[d])
            if verlauf[tief] < 0:
                zeilen.append(f"Hinweis: Dafür reicht das Konto nicht ganz, am {_tagtext(tief)} steht es bei "
                              f"{dauer(verlauf[tief])}. Sag das dem Nutzer.")      # Regel: zeitkonto.sag_das
        if erster == jetzt_bis:
            zeilen.append(f"Das reicht schon jetzt für {was}. Danach bleiben {dauer(verfuegbar[erster] - bedarf)}.")
        elif erster:
            n = sum(jetzt_bis < d <= erster for d in p.dienst)
            zeilen.append(f"Genug für {was} ist nach der Schicht am {_tagtext(erster)} zusammen, das sind noch "
                          f"{_anzahl(n, 'Arbeitstag', 'Arbeitstage')}. Dann stehen {dauer(verlauf[erster])} auf dem Konto.")
            bis = erster
        else:
            fehlt = bedarf - verfuegbar[max(verfuegbar)]
            zeilen.append(f"Mit den eingetragenen Schichten reicht es bis {horizont:%d.%m.%Y} nicht für {was}. Es fehlen "
                          f"{dauer(fehlt)}" + (f", das sind {_anzahl(math.ceil(fehlt / p.plus), 'weiterer Arbeitstag', 'weitere Arbeitstage')}."
                                               if p.plus > 0 else "."))
        zeilen.append(regel)
    leer = sum(jetzt_bis < d <= bis for d in p.leer)
    if leer:
        zeilen.append(f"Hinweis: Zwischen heute und dem {bis:%d.%m.%Y} steht an {_anzahl(leer, 'Werktag', 'Werktagen')} nichts im Kalender. Diese Tage zählen "
                      "als null; wird dort gearbeitet, kommt mehr zusammen. Sag das dem Nutzer.")
    if doppelt := [d for d in p.doppelt if von <= d <= bis]:
        zeilen.append(f"Hinweis: Schicht und frei sind am selben Tag eingetragen, gezählt als Arbeit: {_liste(doppelt)}.")
    if ohne := [d for d in p.ohne_zeit if von <= d <= bis]:
        zeilen.append(f"Hinweis: Dienst ohne Uhrzeit, gezählt als null: {_liste(ohne)}.")
    if unlesbar:
        zeilen.append(f"Hinweis: {unlesbar} Kalendereinträge waren nicht lesbar, die Rechnung kann unvollständig sein.")
    return {"text": "\n".join(zeilen)}
