"""Lädt Prompts aus dem Ordner prompts/ und setzt Platzhalter ein.

Platzhalter stehen als {{name}} im Text. HTML-Kommentare <!-- … --> sind Notizen für Menschen
und werden entfernt, bevor der Text an das Modell geht.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

ORDNER = Path(__file__).resolve().parent.parent / "prompts"
_KOMMENTAR = re.compile(r"<!--.*?-->\s*", re.S)
_PLATZHALTER = re.compile(r"\{\{\s*(\w+)\s*\}\}")


@lru_cache(maxsize=None)
def _roh(name: str) -> str:
    pfad = ORDNER / f"{name}.md"
    try:
        return _KOMMENTAR.sub("", pfad.read_text(encoding="utf-8")).strip()
    except FileNotFoundError:
        raise FileNotFoundError(f"Prompt „{name}“ fehlt: {pfad}") from None


def roh(name: str) -> str:
    """Prompt ohne Kommentare, Platzhalter unersetzt."""
    return _roh(name)


def lade(name: str, **werte) -> str:
    """Prompt mit eingesetzten Platzhaltern. Ein fehlender Wert ist ein Fehler, kein leerer Text."""
    text = _roh(name)

    def ersetzen(m: re.Match) -> str:
        if m.group(1) not in werte:
            raise KeyError(f"Prompt „{name}“: Platzhalter {{{{{m.group(1)}}}}} ohne Wert")
        return str(werte[m.group(1)])

    return _PLATZHALTER.sub(ersetzen, text)
