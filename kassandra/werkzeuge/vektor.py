"""vector_distance: Luftlinie nach mehreren Bewegungen in Himmelsrichtungen."""

from __future__ import annotations

import math

from . import Kontext, WerkzeugFehler, parameter, werkzeug, zahl

_RICHTUNGEN = {
    "nord": (0, 1), "norden": (0, 1), "n": (0, 1), "north": (0, 1),
    "süd": (0, -1), "sued": (0, -1), "sud": (0, -1), "süden": (0, -1), "sueden": (0, -1), "suden": (0, -1),
    "s": (0, -1), "south": (0, -1),
    "ost": (1, 0), "osten": (1, 0), "o": (1, 0), "e": (1, 0), "east": (1, 0),
    "west": (-1, 0), "westen": (-1, 0), "w": (-1, 0),
}
_KOMPASS = ["Norden", "Nordosten", "Osten", "Südosten", "Süden", "Südwesten", "Westen", "Nordwesten"]


def summe(bewegungen: list) -> tuple[float, float]:
    dx = dy = 0.0
    for b in bewegungen:
        r = str(b["direction"]).lower().strip()
        if r not in _RICHTUNGEN:
            raise WerkzeugFehler(f"Unbekannte Richtung: „{b['direction']}“ (nord, süd, ost, west)")
        ux, uy = _RICHTUNGEN[r]
        dx += ux * float(b["distance"])
        dy += uy * float(b["distance"])
    return dx, dy


def kompass(dx: float, dy: float) -> str | None:
    """Die Richtung berechnet der Code, nicht das Modell (es hatte „Nordost“ bei südöstlicher Verschiebung gesagt)."""
    if dx == 0 and dy == 0:
        return None
    return _KOMPASS[round((math.degrees(math.atan2(dx, dy)) % 360) / 45) % 8]


@werkzeug("vector_distance",
          "Berechnet die direkte Luftlinien-Entfernung zum Startpunkt nach mehreren Bewegungen in Himmelsrichtungen "
          "(Nord/Süd/Ost/West). Nutze dieses Tool für Wegstrecken-/Richtungsaufgaben ('X Meilen nach Norden, dann Y "
          "nach Osten...') — niemals selbst die Vektorrechnung durchführen. NICHT für die Entfernung zwischen zwei "
          "Orten oder Städten (dafür city_distance).",
          parameter({"moves": {"type": "array", "description": "Bewegungen in der Reihenfolge, wie sie zurückgelegt wurden",
                               "items": parameter({"direction": {"type": "string", "description": "nord, süd, ost oder west"},
                                                   "distance": {"type": "number", "description": "Zurückgelegte Strecke"}})}}))
def vector_distance(args: dict, k: Kontext) -> dict:
    bewegungen = args.get("moves") or []
    if not isinstance(bewegungen, list) or not bewegungen:
        raise WerkzeugFehler("Keine Bewegungen übergeben")
    dx, dy = summe(bewegungen)
    ergebnis = math.hypot(dx, dy)
    richtung = kompass(dx, dy)
    # Rohkomponenten bewusst nicht im Text: Das Modell leitete daraus sonst selbst (falsch) die Richtung ab.
    text = f"Luftlinie zum Startpunkt: {zahl(ergebnis, 2)}" + (f", Richtung: {richtung}" if richtung else "")
    return {"text": text, "wert": ergebnis,
            "formel": f"√({dx:+.2f}² + {dy:+.2f}²) = √{dx ** 2 + dy ** 2:.2f} ≈ {ergebnis:.2f}"}
