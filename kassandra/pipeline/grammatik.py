"""Grammatikprüfung der Antwort mit LanguageTool.

Liest:     zustand.antwort
Schreibt:  zustand.grammatik (Befunde), ein Schritt „grammatik“; bei modus = korrigieren auch zustand.antwort
           und je Korrektur einen Eingriff „grammatik.korrigiert“

Rechtschreibung und Einheiten werden standardmäßig nicht gemeldet ([grammatik] ignorieren), ebenso ganze
Kategorien wie Stil und Typografie ([grammatik] ignorieren_kategorien). Bei modus = "aus" gibt es keine Anfrage an
LanguageTool. Korrigiert wird nur, was eindeutig und harmlos ist:
eine Regel aus [grammatik] regeln (Standard: Kongruenz), genau EIN Vorschlag, keine Ziffern, kein Code, keine URL,
und der Vorschlag ähnelt dem Original (Endung oder Artikel statt eines anderen Worts).
Standard ist „protokollieren“, die Antwort bleibt dann unverändert.
"""

from __future__ import annotations

import difflib
import re
import time

from ..config import Config
from ..modell.verbindung import DienstFehler
from ..zustand import Schritt, Zustand

# Stellen, die nie angefasst werden: Code, URLs, Mailadressen, Platzhalter
_GESCHUETZT = re.compile(r"```.*?```|`[^`\n]+`|https?://\S+|www\.\S+|\{[^{}\n]{0,40}\}|\S+@\S+\.\w+", re.S)
MAX_ZEICHEN = 6000


def harmlos(text: str, stelle: str, vorschlag: str, start: int, ende: int) -> bool:
    if any(start < m.end() and ende > m.start() for m in _GESCHUETZT.finditer(text)):
        return False
    if re.search(r"\d", stelle) or re.search(r"\d", vorschlag):
        return False
    if not 0.5 <= len(vorschlag) / max(1, len(stelle)) <= 2.0:
        return False
    return difflib.SequenceMatcher(None, stelle.lower(), vorschlag.lower()).ratio() >= 0.6


async def ausfuehren(z: Zustand, lt, config: Config) -> None:
    gk = config.grammatik
    if gk.modus == "aus" or lt is None or z.befehl or not z.antwort.strip() or len(z.antwort) > MAX_ZEICHEN:
        return
    schritt = Schritt("grammatik")
    z.schritte.append(schritt)
    beginn = time.monotonic()
    try:
        treffer = await lt.pruefen(z.antwort)
    except DienstFehler as e:
        schritt.fehler = e.meldung                  # die Antwort bleibt, wie sie ist
        return
    finally:
        schritt.dauer_ms = (time.monotonic() - beginn) * 1000
    text = z.antwort
    aenderungen = []
    for t in treffer:
        if t.regel in gk.ignorieren or t.kategorie in gk.ignorieren_kategorien:
            continue
        befund = {"regel": t.regel, "kategorie": t.kategorie, "text": t.text, "vorschlaege": t.vorschlaege, "meldung": t.meldung,
                  "korrigiert": False}
        z.grammatik.append(befund)
        ende = t.start + t.laenge
        if (gk.modus == "korrigieren" and t.regel in gk.regeln and len(t.vorschlaege) == 1
                and harmlos(text, t.text, t.vorschlaege[0], t.start, ende)):
            aenderungen.append((t.start, ende, t.vorschlaege[0], befund))
    grenze = len(text) + 1
    for start, ende, neu, befund in sorted(aenderungen, key=lambda a: -a[0]):
        if ende > grenze:                            # überlappende Korrekturen auslassen
            continue
        text = text[:start] + neu + text[ende:]
        befund["korrigiert"] = True
        z.eingriff("grammatik.korrigiert", befund["text"], neu)
        grenze = start
    z.antwort = text
