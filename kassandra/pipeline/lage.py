"""Die Lage: Schichten, Termine und auffälliges Wetter eines Zeitraums, fertig berechnet und ohne Sprachmodell.

Grundlage der Wochenmail und des stillen Hintergrunds. Hier entsteht, was in keinem Kalender steht: wie ein Termin zur
Schicht liegt („40 Minuten nach Schichtende“) und ob es auf dem Weg zur Arbeit glatt sein könnte.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from ..config import Config
from ..werkzeuge import Kontext, WerkzeugFehler, _stichworte
from ..werkzeuge import kalender as kal
from ..werkzeuge import wetter as wx
from ..werkzeuge.zeitkonto import dauer
from ..zeit import MONATE, WOCHENTAGE

log = logging.getLogger(__name__)
_TAG = timedelta(days=1)
GEFRIEREND = {48, 56, 57, 66, 67, 71, 73, 75, 77, 85, 86}
GLATT_BIS = 1.0               # °C; Straßen kühlen stärker aus als die Luft in 2 m Höhe
FRUEHER_REGEN = timedelta(hours=12)
STURM_KMH, HITZE = 60, 30


@dataclass
class Tag:
    datum: date
    art: str                                       # wie kalender.tagesarten
    grund: str = ""
    schichten: list[dict] = field(default_factory=list)
    termine: list[dict] = field(default_factory=list)


def tagtext(d: date) -> str:
    return f"{WOCHENTAGE[d.weekday()]}, {d.day}. {MONATE[d.month - 1]}"


def tage_lesen(config: Config, von: date, bis: date) -> list[Tag]:
    ordner = config.werkzeuge.kalender
    if not ordner or not os.path.isdir(ordner):
        return []
    worte = _stichworte.laden(config)
    termine, _ = kal.termine_lesen(ordner, von, bis)
    tage = [Tag(d, a, g) for d, (a, g) in kal.tagesarten(termine, von, bis, worte).items()]
    je_datum = {t.datum: t for t in tage}
    for t in termine:
        art = _stichworte.art(t, worte)
        for d in kal._tage(t, von, bis):
            if art == "dienst":
                je_datum[d].schichten.append(t)
            elif art == "":
                je_datum[d].termine.append(t)
    return tage


def _uhr(t: dict) -> str:
    if t["ganztags"]:
        return "ganztägig"
    return f"{t['beginn']:%H:%M}" + (f"–{t['ende']:%H:%M}" if isinstance(t["ende"], datetime) else "")


def bezug(termin: dict, schichten: list[dict]) -> str:
    """Wie ein Termin zur Schicht desselben Tages liegt."""
    mit_zeit = [s for s in schichten if not s["ganztags"] and isinstance(s["ende"], datetime)]
    if termin["ganztags"] or not mit_zeit:
        return ""
    s, b = mit_zeit[0], termin["beginn"]
    e = termin["ende"] if isinstance(termin["ende"], datetime) else b
    minuten = lambda x: round(x.total_seconds() / 60)
    if e <= s["beginn"]:
        return f"endet {dauer(minuten(s['beginn'] - e))} vor Schichtbeginn" if e > b else \
            f"{dauer(minuten(s['beginn'] - b))} vor Schichtbeginn"
    if b >= s["ende"]:
        return f"{dauer(minuten(b - s['ende']))} nach Schichtende"
    return "ÜBERSCHNEIDET SICH mit der Schicht"


def steht_an(tage: list[Tag]) -> bool:
    """Schicht, Termin, eingetragenes Frei oder ein Feiertag. Eine leere Woche mit Wochenende zählt nicht."""
    return any(t.art in ("dienst", "frei", "andere") or t.termine or (t.art == "regel" and t.grund != "Wochenende")
               for t in tage)


def plan(tage: list[Tag], warnungen: dict[date, list[str]] | None = None) -> str:
    """Jeder Tag eine Zeile, in der Reihenfolge der Woche, mit dem auffälligen Wetter. Fasst man gleiche Tage zusammen („Montag; Donnerstag: nichts eingetragen“),
    bringt das Modell die Woche durcheinander. Folgen gleicher Schichten fasst es selbst zusammen. Steht das Wetter in einem eigenen
    Block, lässt es Warnungen weg."""
    zeilen = []
    for t in tage:
        if t.art == "dienst":
            teile = [f"{s['titel']} {_uhr(s)}" for s in t.schichten]
        elif t.art in ("frei", "regel"):
            teile = [f"frei ({t.grund})" if t.grund.lower() != "frei" else "frei"]
        else:
            teile = []
        teile += [f"{x['titel']} {_uhr(x)}" + (f" ({b})" if (b := bezug(x, t.schichten)) else "")
                  + (f", Ort: {x['ort'].splitlines()[0]}" if x["ort"].strip() else "") for x in t.termine]
        teile = (teile or ["nichts eingetragen"]) + (warnungen or {}).get(t.datum, [])
        zeilen.append(f"- {tagtext(t.datum)}: {'; '.join(teile)}")
    return "\n".join(zeilen)


def auffaellig(tag: Tag, stunden: list[dict]) -> list[str]:
    """Nur Wetter, das etwas ändert: Frost, Glätte und Regen auf dem Weg zu Schicht oder Termin; Sturm, Gewitter, Hitze.
    An einem freien Tag ohne Termin ist Frost am Morgen keine Nachricht."""
    aus = []
    wege = [(f"vor der {s['titel']}", s["beginn"] - timedelta(hours=1), s["beginn"]) for s in tag.schichten if not s["ganztags"]]
    wege += [(f"nach der {s['titel']}", s["ende"], s["ende"] + timedelta(hours=1)) for s in tag.schichten
             if isinstance(s["ende"], datetime)]
    if not tag.schichten:
        wege = [(f"vor {t['titel']}", t["beginn"] - timedelta(hours=1), t["beginn"]) for t in tag.termine if not t["ganztags"]]
    for name, von, bis in wege:
        fenster = [s for s in stunden if von - timedelta(minutes=59) <= s["zeit"] <= bis and s["temp"] is not None]
        if not fenster:
            continue
        kalt = min(s["temp"] for s in fenster)
        nass = any(s["menge"] >= 0.1 for s in stunden if von - FRUEHER_REGEN <= s["zeit"] <= bis)
        if kalt <= GLATT_BIS and (nass or any(s["code"] in GEFRIEREND for s in fenster)):
            aus.append(f"{name} {round(kalt)} °C und feucht, Glätte möglich")
        elif kalt <= 0:
            aus.append(f"{name} {round(kalt)} °C, Frost")
        elif sum(s["menge"] for s in fenster) >= 0.5 and max(s["p"] for s in fenster) >= 60:
            aus.append(f"{name} wahrscheinlich Regen")
    heute = [s for s in stunden if s["zeit"].date() == tag.datum]
    if heute:
        if (b := max(s["boeen"] for s in heute)) >= STURM_KMH:
            aus.append(f"Böen bis {round(b)} km/h")
        if any((s["code"] or 0) >= 95 for s in heute):
            aus.append("Gewitter möglich")
        if (h := max((s["temp"] for s in heute if s["temp"] is not None), default=0)) >= HITZE:
            aus.append(f"heiß, bis {round(h)} °C")
    return aus


async def wetter(config: Config, tage: list[Tag], ort: str = "") -> tuple[str, dict[date, list[str]]]:
    """(Spanne der Temperaturen, Auffälliges je Tag); beides leer, wenn es keine Vorhersage gibt."""
    grenze = date.today() + wx.VORHERSAGE_TAGE * _TAG
    tage = [t for t in tage if date.today() <= t.datum <= grenze]
    if not tage:
        return "", {}
    try:
        name, stunden = await wx.stunden(ort or config.werkzeuge.heimatort, max(tage[0].datum - _TAG, date.today()),
                                         min(tage[-1].datum + _TAG, grenze))
    except WerkzeugFehler as e:
        log.warning("Lage ohne Wetter: %s", e)
        return "", {}
    temps = [s["temp"] for s in stunden if s["temp"] is not None and tage[0].datum <= s["zeit"].date() <= tage[-1].datum]
    if not temps:
        return "", {}
    # Kein „nichts Auffälliges“: Geprüft sind nur die Wege, das Modell machte daraus eine Entwarnung für die ganze Woche.
    return (f"Wetter in {name}: {round(min(temps))} bis {round(max(temps))} °C",
            {t.datum: a for t in tage if (a := auffaellig(t, stunden))})


async def lesen(config: Config, von: date, bis: date, ort: str = "") -> tuple[list[Tag], str]:
    """(Tage, Text aus Plan und Wetter)."""
    tage = await asyncio.to_thread(tage_lesen, config, von, bis)
    if not tage:
        return [], ""
    spanne, warnungen = await wetter(config, tage, ort)
    return tage, "\n".join(t for t in (plan(tage, warnungen), spanne) if t)


# --- Stiller Hintergrund ----------------------------------------------------------------------------

OHNE_WERKZEUG = ("bewertung", "frage")        # Typen, bei denen die Situation mitkommt


def _stand(s: dict, jetzt: datetime) -> str:
    if s["ganztags"] or not isinstance(s["ende"], datetime):
        return ""
    if jetzt >= s["ende"]:
        return ", schon vorbei"
    if jetzt >= s["beginn"]:
        return ", läuft gerade"
    return f", beginnt in {dauer(round((s['beginn'] - jetzt).total_seconds() / 60))}" if s["beginn"].date() == jetzt.date() else ""


def heute_und_morgen(config: Config, jetzt: datetime) -> str:
    """Nur was eingetragen ist; aus einem leeren Tag soll niemand etwas schließen."""
    zeilen = []
    for wort, tag in zip(("heute", "morgen"), tage_lesen(config, jetzt.date(), jetzt.date() + _TAG)):
        teile = [f"{x['titel']} {_uhr(x)}{_stand(x, jetzt)}" for x in tag.schichten + tag.termine]
        if tag.art in ("frei", "regel"):
            teile.insert(0, f"frei ({tag.grund})" if tag.grund.lower() != "frei" else "frei")
        if teile:
            zeilen.append(f"{wort}: {'; '.join(teile)}")
    return "\n".join(zeilen)


async def situation(config: Config, jetzt: datetime, ort: str = "") -> str:
    """Wetter jetzt, Schichten und Termine von heute und morgen. Fehlt etwas, fehlt es eben."""
    async def himmel() -> str:
        try:
            return (await wx.weather({}, Kontext(jetzt=jetzt, config=config, heimatort=ort)))["text"]
        except WerkzeugFehler:
            return ""
    termine, wetter_jetzt = await asyncio.gather(asyncio.to_thread(heute_und_morgen, config, jetzt.replace(tzinfo=None)), himmel())
    return "\n".join(t for t in (termine, f"Wetter: {wetter_jetzt}" if wetter_jetzt else "") if t)
