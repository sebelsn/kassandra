"""Werkzeuge: eine Datei pro Thema, jedes Werkzeug meldet sich selbst an.

Ein Werkzeug ist eine Funktion mit dem Dekorator @werkzeug(...). Darin steht alles an einer Stelle:
Name, Beschreibung und Parameter für das Modell, die Funktion selbst und optional eine Plausibilitätsprüfung.

    @werkzeug("date_info", "Wochentag und Kalenderwoche eines Datums.", {...parameter...})
    def date_info(args: dict, k: Kontext) -> dict:
        ...
        return {"text": "Montag, 4. Mai 2026, KW 19", ...}

Die Funktion gibt ein dict zurück. Pflicht ist "text": so sieht die Antwortstufe das Ergebnis.
Optional: "wert" (Zahl), "einheit", "formel". Bei einem Problem wirft sie WerkzeugFehler mit einem
verständlichen Satz. Werkzeuge dürfen synchron oder async sein.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import math
import pkgutil
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable

from ..zustand import WerkzeugErgebnis


class WerkzeugFehler(Exception):
    """Das Werkzeug kann mit diesen Argumenten nichts anfangen. Die Meldung geht ans Modell."""


@dataclass
class Kontext:
    """Was ein Werkzeug über die aktuelle Anfrage wissen darf."""
    jetzt: datetime = field(default_factory=datetime.now)
    config: Any = None
    heimatort: str = ""                 # Wohnort aus den Fakten; geht [werkzeuge] heimatort vor

    @property
    def heute(self) -> date:
        return self.jetzt.date()


@dataclass
class Werkzeug:
    name: str
    beschreibung: str
    parameter: dict
    funktion: Callable
    pruefen: Callable | None = None     # (ergebnis-dict) -> Liste von Warnungen
    verfuegbar: Callable | None = None  # (config) -> bool; None = immer verfügbar

    def schema(self) -> dict:
        return {"type": "function",
                "function": {"name": self.name, "description": self.beschreibung, "parameters": self.parameter}}


_REGISTER: dict[str, Werkzeug] = {}
_GELADEN = False


def werkzeug(name: str, beschreibung: str, parameter: dict, pruefen: Callable | None = None,
             verfuegbar: Callable | None = None):
    """Dekorator: meldet eine Funktion als Werkzeug an.

    verfuegbar(config) entscheidet, ob das Werkzeug angeboten wird (z. B. nur mit Kalenderpfad).
    """
    def anmelden(funktion: Callable) -> Callable:
        if name in _REGISTER:
            raise ValueError(f"Werkzeug „{name}“ ist doppelt angemeldet")
        _REGISTER[name] = Werkzeug(name, beschreibung.strip(), parameter, funktion, pruefen, verfuegbar)
        return funktion
    return anmelden


def _laden():
    """Importiert alle Werkzeug-Dateien dieses Ordners, damit sie sich anmelden."""
    global _GELADEN
    if _GELADEN:
        return
    for modul in pkgutil.iter_modules(__path__):
        if not modul.name.startswith("_"):
            importlib.import_module(f"{__name__}.{modul.name}")
    _GELADEN = True


def namen(config=None) -> list[str]:
    """Alle Werkzeuge, die mit dieser Config verfügbar sind (ohne Config: alle angemeldeten)."""
    _laden()
    if config is None:
        return list(_REGISTER)
    return [n for n, w in _REGISTER.items() if w.verfuegbar is None or w.verfuegbar(config)]


def holen(name: str) -> Werkzeug | None:
    _laden()
    return _REGISTER.get(name)


def schemas(auswahl: list[str]) -> list[dict]:
    _laden()
    return [_REGISTER[n].schema() for n in auswahl if n in _REGISTER]


async def ausfuehren(name: str, argumente: dict, kontext: Kontext) -> WerkzeugErgebnis:
    """Führt ein Werkzeug aus. Wirft nie: jeder Fehler landet im Ergebnis."""
    ergebnis = WerkzeugErgebnis(name=name, argumente=dict(argumente))
    w = holen(name)
    if w is None:
        ergebnis.fehler = f"Unbekanntes Werkzeug: {name}"
        return ergebnis
    try:
        if inspect.iscoroutinefunction(w.funktion):
            roh = await w.funktion(argumente, kontext)
        else:
            roh = await asyncio.to_thread(w.funktion, argumente, kontext)
    except WerkzeugFehler as e:
        ergebnis.fehler = str(e)
    except (KeyError, TypeError, ValueError) as e:
        ergebnis.fehler = f"Ungültige Argumente ({type(e).__name__}: {e})"
    except Exception as e:                      # ein Werkzeugfehler darf die Antwort nie stoppen
        ergebnis.fehler = f"Interner Fehler ({type(e).__name__}: {e})"
    else:
        ergebnis.text = str(roh.get("text", ""))
        ergebnis.wert = roh.get("wert")
        ergebnis.einheit = str(roh.get("einheit") or "")
        ergebnis.formel = str(roh.get("formel") or "")
        if w.pruefen:
            ergebnis.warnungen = list(w.pruefen(roh) or [])
    if ergebnis.fehler:
        ergebnis.text = f"Fehler: {ergebnis.fehler}"
    return ergebnis


# --- Hilfen für alle Werkzeuge ----------------------------------------------------------

def zahl(x: float, stellen: int = 4) -> str:
    """Zahl in deutscher Schreibweise: 1.234,5678 → „1.234,5678“, 2.0 → „2“, 0.375 → „0,375“."""
    if isinstance(x, int) or (isinstance(x, float) and x.is_integer() and abs(x) < 1e15):
        return f"{int(x):,}".replace(",", ".")
    if not math.isfinite(x):
        return str(x)
    text = f"{x:,.{stellen}f}".rstrip("0").rstrip(".")
    return text.replace(",", "§").replace(".", ",").replace("§", ".")


def parameter(eigenschaften: dict, pflicht: list[str] | None = None) -> dict:
    """Kurzform für ein Parameter-Schema: parameter({"date": {...}}, ["date"])."""
    return {"type": "object", "properties": eigenschaften,
            "required": pflicht if pflicht is not None else list(eigenschaften),
            "additionalProperties": False}
