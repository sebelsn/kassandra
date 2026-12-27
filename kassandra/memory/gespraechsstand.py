"""Gesprächsstand: die letzten Turns eines Gesprächs laden und den aktuellen Turn speichern.

laden()      vor der Analyse: füllt zustand.letzte_turns, .gespraechsstand, .vorherige_fragen und – wenn ältere
             Turns aus dem Fenster gefallen sind – .kurzfassung
speichern()  nach der Antwort: legt den Turn in der Datenbank ab

Der Gesprächsstand kommt aus dem jüngsten Turn, in dem die Analyse ein Thema erkannt hat. Ist die Analyse
im letzten Turn gescheitert, bleibt so der Stand davor erhalten.
"""

from __future__ import annotations

from ..config import MemoryConfig
from ..werkzeuge import zahl
from ..zustand import Gespraechsstand, Turn, WerkzeugErgebnis, Zustand
from . import anrede
from .datenbank import Datenbank
from .kurzfassung import bauen as kurzfassung_bauen, kern


def laden(z: Zustand, db: Datenbank, mc: MemoryConfig) -> None:
    if not z.gespraech:
        return
    alle = db.letzte_turns(z.gespraech, z.zeit, 200, mc.kurzfassung_tage * 24 * 60)
    wer = anrede.namen(alle)
    turns = anrede.bereinigt(db.letzte_turns(z.gespraech, z.zeit, mc.turns, mc.max_minuten), wer)
    z.letzte_turns = turns
    if turns:
        z.vorherige_fragen = [t.frage for t in turns[-2:]]
    if mc.kurzfassung:
        aeltere = alle[:len(alle) - len(turns)]       # das Fenster sind immer die jüngsten Turns
        z.kurzfassung = kurzfassung_bauen(anrede.bereinigt(aeltere, wer), mc.kurzfassung_zeichen)
    if turns:
        z.gespraechsstand.letzte_antwort = kern(turns[-1].antwort, 160)
    for t in reversed(turns):
        if t.thema:
            z.gespraechsstand = Gespraechsstand(thema=t.thema, begriffe=t.begriffe[:3],
                                                letzte_tools=t.tools, letzter_wert=t.letzter_wert,
                                                letzte_antwort=z.gespraechsstand.letzte_antwort)
            break


def letzter_wert(werkzeuge: list[WerkzeugErgebnis]) -> str:
    """Das letzte Zahlenergebnis eines Werkzeugs, z. B. „330 km“ oder „2 Stunden 15 Minuten“."""
    for w in reversed(werkzeuge):
        if w.ok and isinstance(w.wert, (int, float)):
            if w.text.startswith("Ergebnis: ") and len(w.text) <= 60:
                return w.text[len("Ergebnis: "):]
            return f"{zahl(w.wert, 3)} {w.einheit}".strip()
    return ""


def speichern(z: Zustand, db: Datenbank, ohne_antwort: bool = False) -> None:
    """Nur Turns mit Antwort; ohne Antwort hat Kassandra nichts gesagt, woran man anschließen könnte.
    ohne_antwort=True nur für reine Analyse-Läufe (kassandra analyse)."""
    if not z.gespraech or not (z.antwort or ohne_antwort):
        return
    a = z.analyse
    db.turn_speichern(z.gespraech, Turn(
        zeit=z.zeit, frage=z.frage, antwort=z.antwort,
        thema=a.thema if a else "", typ=a.typ if a else "", begriffe=a.begriffe if a else [],
        tools=[w.name for w in z.werkzeuge if w.ok] or (a.tools if a else []),
        letzter_wert=letzter_wert(z.werkzeuge)))
