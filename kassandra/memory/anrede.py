"""Nimmt die Anrede mit Namen aus Kassandras früheren Antworten, bevor das Modell den Verlauf liest.

Es ahmt sich selbst nach: Steht in seinen alten Antworten „…, Martin.“, schreibt es den Namen in jede neue. Eine Regel im Prompt
kommt gegen mehrere eigene Beispiele nicht an. Die Sätze des Nutzers bleiben unverändert, daraus kennt es den Namen weiterhin.
# Regel: verlauf.ohne_anrede
"""

from __future__ import annotations

import re
from dataclasses import replace

from ..zustand import Turn

_NAME = r"[A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?"
_VORSTELLUNG = re.compile(rf"\b(?i:ich bin(?: der| die|'s)?|ich heiße|mein name ist|hier ist)\s*,?\s+({_NAME})\b")
_GRUSS = r"Hallo|Hi|Hey|Moin|Servus|Guten Morgen|Guten Tag|Guten Abend|Gute Nacht"


def namen(turns: list[Turn]) -> set[str]:
    """Womit sich der Nutzer vorgestellt hat. Fängt auch „Ich bin Mechaniker“, das schadet nicht: Entfernt wird nur die Anrede."""
    return {m[1] for t in turns for m in _VORSTELLUNG.finditer(t.frage)}


def ohne(text: str, wer: set[str]) -> str:
    for name in map(re.escape, wer):
        text = re.sub(rf"(^|[.!?…]\s+){name}\s*[,–—]\s*(\w)", lambda m: m[1] + m[2].upper(), text)       # „Martin, das …“
        text = re.sub(rf"\b({_GRUSS}),?\s+{name}\b", r"\1", text)                                       # „Guten Morgen Martin“
        text = re.sub(rf",\s+{name}(?=\s*(?:[,.!?;:–—]|$))", "", text)                                  # „…, Martin.“
    return text


def bereinigt(turns: list[Turn], wer: set[str]) -> list[Turn]:
    return [replace(t, antwort=ohne(t.antwort, wer)) for t in turns] if wer else turns
