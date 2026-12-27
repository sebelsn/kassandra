"""Antwortstufe: Kassandra formuliert die Antwort aus Material und Regeln.

Liest:     zustand (über kontext.bauen)
Schreibt:  zustand.kontext, .antwort, .denken, ein Schritt „antwort“, ggf. Eingriffe

Nachbearbeitung (abschaltbar in [antwort], jede wird als Eingriff gezählt):
  fett_entfernen          **fett** → fett (Mail ist reiner Text)
  abgeschnitten_kuerzen   bei Abbruch durch max_tokens am letzten vollständigen Satz enden
"""

from __future__ import annotations

import re

from .. import prompts
from ..config import Config
from ..modell.sprachmodell import Sprachmodell
from ..modell.verbindung import DienstFehler
from ..zustand import Schritt, Zustand
from . import kontext

_CODE = re.compile(r"(```.*?```|`[^`\n]+`)", re.S)
_FETT = re.compile(r"\*\*(.+?)\*\*|__(.+?)__", re.S)
_SATZENDE = re.compile(r"(?<!\d)[.!?](?=\s|$)")


def fett_entfernen(text: str) -> str:
    """**fett** und __fett__ ohne die Zeichen; Code bleibt unverändert."""
    if "**" not in text and "__" not in text:
        return text
    teile = _CODE.split(text)
    for i in range(0, len(teile), 2):
        teile[i] = _FETT.sub(lambda m: m.group(1) or m.group(2), teile[i])
    return "".join(teile)


def am_satzende_kuerzen(text: str) -> str:
    """Am letzten vollständigen Satz enden, wenn mindestens die Hälfte bleibt."""
    t = text.rstrip()
    if not t or t.endswith((".", "!", "?", ":", ")", "```")):
        return text
    enden = list(_SATZENDE.finditer(t))
    if not enden or enden[-1].end() < len(t) * 0.5:
        return text
    return t[:enden[-1].end()]


async def ausfuehren(z: Zustand, modell: Sprachmodell, config: Config) -> None:
    schritt = Schritt("antwort")
    z.schritte.append(schritt)
    aw = config.antwort
    z.kontext = kontext.bauen(z, config.memory.max_zeichen, config.regeln.aus)
    nachrichten = [{"role": "system", "content": prompts.lade("persona")},
                   {"role": "user", "content": z.kontext}]
    denken = aw.denken_fuer(z.analyse.typ if z.analyse else "")
    while True:
        try:
            a = await modell.chat(nachrichten, denken=denken, max_tokens=aw.max_tokens, temperatur=aw.temperatur,
                                  top_p=aw.top_p, top_k=aw.top_k, min_p=aw.min_p, zeitlimit=aw.zeitlimit)
        except DienstFehler as e:
            schritt.fehler = e.meldung
            return
        schritt.dauer_ms += a.dauer_s * 1000
        schritt.tokens_prompt = a.tokens_prompt
        schritt.tokens_antwort += a.tokens_antwort
        schritt.fenster = max(schritt.fenster, a.tokens_prompt + a.tokens_antwort)
        schritt.tokens_pro_s, schritt.denken_zeichen = a.tokens_pro_s, schritt.denken_zeichen + len(a.denken)
        z.denken = a.denken or z.denken
        text = a.text.strip()
        if text or denken is None or not a.abgeschnitten:
            break
        z.eingriff("antwort.ohne_denken", f"{len(a.denken)} Zeichen gedacht, keine Antwort", "noch einmal ohne Denken")
        denken = None
    if not text:
        schritt.fehler = "leere Antwort" + (" (max_tokens aufgebraucht)" if a.abgeschnitten else "")
        return
    if aw.fett_entfernen:
        neu = fett_entfernen(text)
        if neu != text:
            z.eingriff("antwort.fett_entfernt", text.count("**") + text.count("__"), "")
            text = neu
    if a.abgeschnitten:
        if aw.abgeschnitten_kuerzen:
            neu = am_satzende_kuerzen(text)
            if neu != text:
                z.eingriff("antwort.abgeschnitten_gekuerzt", len(text), len(neu))
                text = neu
        else:
            z.eingriff("antwort.abgeschnitten", len(text), "")
    z.antwort = text
