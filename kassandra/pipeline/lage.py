"""Die Lage: Schichten, Termine und Wetter eines Zeitraums, fertig berechnet und ohne Sprachmodell.

Grundlage der Wochenmail und des stillen Hintergrunds. Hier entsteht, was in keinem Kalender steht: wie ein Termin zur
Schicht liegt („40 Minuten nach Schichtende“) und wie das Wetter der Woche im Ganzen wird.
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
SCHNEE, GEWITTER = {71, 73, 75, 77, 85, 86}, {95, 96, 99}
REGENTAG_MM, REGENTAG_P = 1.0, 60              # ab dieser Menge und Wahrscheinlichkeit zählt ein Tag als Regentag; 60 % wie wetter.einordnung
STURM_KMH, HITZE = 60, 30
ZAHLWORT = ["", "einem", "zwei", "drei", "vier", "fünf", "sechs", "sieben"]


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


def plan(tage: list[Tag]) -> str:
    """Jeder Tag eine Zeile, in der Reihenfolge der Woche. Fasst man gleiche Tage zusammen („Montag; Donnerstag: nichts eingetragen“),
    bringt das Modell die Woche durcheinander. Folgen gleicher Schichten fasst es selbst zusammen."""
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
        zeilen.append(f"- {tagtext(t.datum)}: {'; '.join(teile) or 'nichts eingetragen'}")
    return "\n".join(zeilen)


def _an_tagen(n: int, was: str) -> str:
    return f"an {ZAHLWORT[n]} {'Tag' if n == 1 else 'Tagen'} {was}"


def wetterbericht(tage: list[list[dict]]) -> str:
    """Die ganze Woche in wenigen Angaben, aus den Stunden je Tag. Bewusst ohne Wochentage: Hängt Wetter an einem Tag, klingt das nach
    einem Haken („Mittwoch ist frei, allerdings mit Böen“)."""
    alle = [s for tag in tage for s in tag]
    hell = [s["code"] for s in alle if 8 <= s["zeit"].hour < 18 and s["code"] is not None]
    temps = [s["temp"] for s in alle if s["temp"] is not None]
    if not hell or not temps:
        return ""
    klar, grau = sum(c <= 1 for c in hell) / len(hell), sum(c >= 3 for c in hell) / len(hell)
    teile = ["meist klar" if klar >= 0.5 else "meist bedeckt" if grau >= 0.5 else "wechselnd bewölkt",
             f"{round(min(temps))} bis {round(max(temps))} °C"]
    nass = [tag for tag in tage if sum(s["menge"] for s in tag) >= REGENTAG_MM and max(s["p"] for s in tag) >= REGENTAG_P]
    schnee = [tag for tag in nass if any(s["code"] in SCHNEE for s in tag)]
    if n := len(nass) - len(schnee):
        teile.append(_an_tagen(n, "Regen"))
    if schnee:
        teile.append(_an_tagen(len(schnee), "Schnee"))
    if not nass:
        teile.append("kein Regen" if sum(s["menge"] for s in alle) < 0.1 else "kaum Regen")
    for was, trifft in (("Frost", lambda s: s["temp"] is not None and s["temp"] < 0),
                        ("Gewitter möglich", lambda s: s["code"] in GEWITTER),
                        (f"mindestens {HITZE} °C", lambda s: s["temp"] is not None and s["temp"] >= HITZE)):
        if n := sum(any(trifft(s) for s in tag) for tag in tage):
            teile.append(_an_tagen(n, was))
    if (b := max(s["boeen"] for s in alle)) >= STURM_KMH:
        teile.append(f"Böen bis {round(b)} km/h")
    return "; ".join(teile)


async def wetter(config: Config, tage: list[Tag], ort: str = "") -> str:
    """„Wetter der ganzen Woche in …“ oder „“, wenn die Vorhersage nicht für alle Tage reicht."""
    heute = date.today()
    if not tage or tage[0].datum < heute or tage[-1].datum > heute + wx.VORHERSAGE_TAGE * _TAG:
        return ""
    try:
        name, stunden = await wx.stunden(ort or config.werkzeuge.heimatort, tage[0].datum, tage[-1].datum)
    except WerkzeugFehler as e:
        log.warning("Lage ohne Wetter: %s", e)
        return ""
    je_tag = [[s for s in stunden if s["zeit"].date() == t.datum] for t in tage]
    bericht = wetterbericht(je_tag) if all(je_tag) else ""
    return f"Wetter der ganzen Woche in {name}: {bericht}" if bericht else ""


async def lesen(config: Config, von: date, bis: date, ort: str = "") -> tuple[list[Tag], str, str]:
    """(Tage, Plan, Wetter)."""
    tage = await asyncio.to_thread(tage_lesen, config, von, bis)
    return (tage, plan(tage), await wetter(config, tage, ort)) if tage else ([], "", "")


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
