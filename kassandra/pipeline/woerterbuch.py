"""Wörterbuch (Wiktionary): der Eintrag zu einem Wort. Ohne Sprachmodell. Zwei Modi wie beim Nachschlagen:

  explizit (/dict!)   Hauptquelle; ohne Eintrag ehrlich „kein Eintrag“ (nie ein ähnliches Wort)
  Hintergrund         ohne Befehl, wenn die Analyse ein Wort nennt (Feld „wort“: nach Bedeutung, Herkunft,
                      Schreibung, Grammatik … eines Wortes gefragt) und kein Werkzeug angefordert hat. Ohne Eintrag
                      steht nichts im Kontext.

Liest:     zustand.woerterbuch_befehl (befehle.py), .frage, .analyse (wort, tools)
Schreibt:  zustand.woerterbuch, ein Schritt „woerterbuch“
"""

from __future__ import annotations

import asyncio
import re
import time

from ..config import Config
from ..wiki import woerterbuch
from ..zustand import Schritt, Zustand

_ZITAT = re.compile(r'"([^"\n]{1,60})"|„([^“”\n]{1,60})[“”]|(?<!\w)\'([^\'\n]{1,60})\'(?!\w)')


def suchwort(z: Zustand) -> str:
    """Begriff in Anführungszeichen, sonst das Wort der Analyse, sonst (nur bei /dict!) die Frage, wenn sie ein
    einzelnes Wort ist."""
    for m in _ZITAT.finditer(z.frage):
        return " ".join(next(g for g in m.groups() if g).split())
    if z.analyse is not None and z.analyse.wort:
        return z.analyse.wort
    kurz = z.frage.strip(" \t\r\n.!?,;:")
    if z.woerterbuch_befehl and kurz and len(kurz.split()) <= 2:
        return kurz
    return ""


async def ausfuehren(z: Zustand, lexikon, config: Config) -> None:
    explizit = z.woerterbuch_befehl
    a = z.analyse
    if not explizit and (not config.wiki.woerterbuch_hintergrund or a is None or not a.wort or a.tools):
        return
    zim = getattr(lexikon, "woerterbuch", None) if lexikon is not None else None
    if zim is None and not explizit:
        return
    schritt = Schritt("woerterbuch")
    z.schritte.append(schritt)
    beginn = time.monotonic()
    wort = suchwort(z)
    eintrag = {"modus": "explizit" if explizit else "hintergrund", "wort": wort, "titel": "", "url": "", "text": "",
               "grundform": "", "hat_bedeutungen": False, "abschnitte": [], "hinweis": ""}
    try:
        if zim is None:
            eintrag["hinweis"] = "Wörterbuch nicht eingerichtet"
        elif not wort:
            eintrag["hinweis"] = "kein Wort erkannt"
        else:
            e = await asyncio.to_thread(woerterbuch.eintrag, zim, wort)
            if e is None:
                eintrag["hinweis"] = f"kein deutscher Eintrag zu „{wort}“"
            else:
                eintrag.update(titel=e.titel, url=e.url, text=e.text, grundform=e.grundform,
                               hat_bedeutungen=e.hat_bedeutungen, abschnitte=e.abschnitte)
    except Exception as ex:
        schritt.fehler = f"{type(ex).__name__}: {ex}"
        eintrag["hinweis"] = f"Wörterbuch fehlgeschlagen: {schritt.fehler}"
    finally:
        schritt.dauer_ms = (time.monotonic() - beginn) * 1000
    z.woerterbuch = eintrag
