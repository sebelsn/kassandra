"""Kurzfassung des früheren Gesprächs: die Turns, die aus dem Fenster der letzten Turns gefallen sind.

Ohne Modellaufruf: je Turn eine Zeile mit der Frage des Nutzers und dem Kern der Antwort (erster Satz, ein
Schlusssatz mit Rückfrage oder Angebot, dazu das letzte Zahlenergebnis). So bleibt erhalten, was der Nutzer gesagt hat,
und Zahlen gehen nicht verloren. Eine vom Modell fortgeschriebene Kurzfassung verlor den Anfang langer Gespräche.

Wird es zu lang, bleibt der erste Turn (oft der Gegenstand des Gesprächs) und die jüngsten; dazwischen fällt weg.
"""

from __future__ import annotations

import re

from ..zustand import Turn

_SATZENDE = re.compile(r"(?<!\d)(?<!\b[A-Za-zÄÖÜäöü])[.!?](?=\s|$)")


# Ein Schlusssatz, an den der Nutzer anknüpfen kann („Wenn du magst, können wir als Nächstes …“).
# Regel: kurzfassung.schlusssatz
_ANGEBOT = re.compile(r"\b(wenn du (magst|willst|möchtest)|möchtest du|willst du|soll ich|sollen wir|können wir|"
                      r"magst du|als nächstes)\b", re.I)


def _kuerzen(text: str, max_zeichen: int) -> str:
    return text if len(text) <= max_zeichen else text[:max_zeichen - 1].rstrip() + "…"


def kern(antwort: str, max_zeichen: int = 200) -> str:
    """Der erste Satz der Antwort (ist er sehr kurz, auch der zweite), höchstens max_zeichen. Endet die Antwort mit
    einer Rückfrage oder einem Angebot, kommt dieser Schlusssatz dazu (ebenfalls höchstens max_zeichen)."""
    text = " ".join(antwort.split())
    enden = [m.end() for m in _SATZENDE.finditer(text)]
    ende = 0
    for i, e in enumerate(enden):
        ende = e
        if ende >= 20 or i == 1:
            break
    kurz = _kuerzen(text[:ende] if ende else text, max_zeichen)
    if len(enden) >= 2 and enden[-1] > ende:
        vorletztes = max((e for e in enden[:-1] if e >= ende), default=ende)
        schluss = text[vorletztes:].strip()
        if schluss and (schluss.endswith("?") or _ANGEBOT.search(schluss)):
            kurz += " … " + _kuerzen(schluss, max_zeichen)
    return kurz


def zeile(t: Turn) -> str:
    text = f"- Nutzer: {' '.join(t.frage.split())} → Kassandra: {kern(t.antwort)}"
    if t.letzter_wert and t.letzter_wert not in text:
        text += f" (Ergebnis: {t.letzter_wert})"
    return text


def bauen(aeltere: list[Turn], max_zeichen: int) -> str:
    """aeltere: älteste zuerst. Erster Turn immer, dann von den jüngsten rückwärts, solange max_zeichen reicht."""
    zeilen = [zeile(t) for t in aeltere if t.antwort]
    if not zeilen:
        return ""
    if sum(len(z) + 1 for z in zeilen) <= max_zeichen:
        return "\n".join(zeilen)
    erste, rest = zeilen[0], zeilen[1:]
    platz = max_zeichen - len(erste) - len("\n- …\n")
    hinten: list[str] = []
    for z in reversed(rest):
        if len(z) + 1 > platz:
            break
        hinten.insert(0, z)
        platz -= len(z) + 1
    return "\n".join([erste, "- …", *hinten] if len(hinten) < len(rest) else [erste, *hinten])
