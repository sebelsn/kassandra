"""Liest Fragenkataloge (pruefstand/fragen/*.md).

Format:  „## 8. Rechnen …“ beginnt einen Abschnitt, „**BK21**“ eine Kette, „B1001. Frage“ eine Frage.
Fragen einer Kette gehören zum selben Gespräch; eine Leerzeile oder ein neuer Abschnitt beendet die Kette.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_FRAGE = re.compile(r"^([A-Z]+\d+)\.\s+(.+)$")
_KETTE = re.compile(r"^\*\*([A-Z]+K\d+)\*\*$")
_ABSCHNITT = re.compile(r"^##\s+(\d+)\.\s+(.+)$")


@dataclass
class Frage:
    id: str
    text: str
    abschnitt: str = ""        # Nummer des Abschnitts, z. B. "8"
    kette: str = ""            # z. B. "BK21", leer = einzeln


def lies(pfad: Path) -> list[Frage]:
    fragen, abschnitt, kette = [], "", ""
    for zeile in Path(pfad).read_text(encoding="utf-8").splitlines():
        zeile = zeile.strip()
        if m := _ABSCHNITT.match(zeile):
            abschnitt, kette = m.group(1), ""
        elif m := _KETTE.match(zeile):
            kette = m.group(1)
        elif m := _FRAGE.match(zeile):
            fragen.append(Frage(m.group(1), m.group(2), abschnitt, kette))
        elif not zeile:
            kette = ""
    return fragen


def auswaehlen(fragen: list[Frage], nur: str = "", abschnitte: str = "") -> list[Frage]:
    """nur: Kennungen mit Komma („B1001,B1002“); abschnitte: Nummern mit Komma („8,9“)."""
    if nur:
        ids = {x.strip() for x in nur.split(",") if x.strip()}
        fragen = [f for f in fragen if f.id in ids]
    if abschnitte:
        nr = {x.strip() for x in abschnitte.split(",") if x.strip()}
        fragen = [f for f in fragen if f.abschnitt in nr]
    return fragen
