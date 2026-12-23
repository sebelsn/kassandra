"""city_distance: Luftlinie und Richtung zwischen zwei Orten auf der Erde (Ortssuche wie beim Wetter).

# Regel: entfernung.eigenes_werkzeug
"""

from __future__ import annotations

import math

from . import Kontext, parameter, werkzeug, zahl
from .vektor import kompass
from .wetter import ort_finden

ERDRADIUS_KM = 6371.0


def luftlinie(b1: float, l1: float, b2: float, l2: float) -> float:
    """Großkreis-Entfernung in km (Haversine)."""
    p1, p2, db, dl = map(math.radians, (b1, b2, b2 - b1, l2 - l1))
    a = math.sin(db / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * ERDRADIUS_KM * math.asin(math.sqrt(a))


def richtung(b1: float, l1: float, b2: float, l2: float) -> str | None:
    """Anfangsrichtung von Ort 1 nach Ort 2 als Himmelsrichtung."""
    p1, p2, dl = math.radians(b1), math.radians(b2), math.radians(l2 - l1)
    ost = math.sin(dl) * math.cos(p2)
    nord = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return kompass(ost, nord)


@werkzeug("city_distance",
          "Luftlinie (km und Meilen) und Himmelsrichtung zwischen zwei Orten auf der Erde, z. B. 'Wie weit ist Köln "
          "von Berlin entfernt?'. Für Orte, Städte und Länder IMMER dieses Tool – nicht vector_distance, das nur "
          "Bewegungen in Himmelsrichtungen addiert. Keine Fahrstrecke, keine Fahrzeit.",
          parameter({"from_place": {"type": ["string", "null"], "description": "Startort; leer = Heimatort"},
                     "to_place": {"type": "string", "description": "Zielort"}}, ["to_place"]))
async def city_distance(args: dict, k: Kontext) -> dict:
    cfg = k.config.werkzeuge if k.config else None
    start = (args.get("from_place") or "").strip() or k.heimatort or (cfg.heimatort if cfg else "Berlin")
    b1, l1, n1 = await ort_finden(start)
    b2, l2, n2 = await ort_finden(str(args["to_place"]))
    km = luftlinie(b1, l1, b2, l2)
    r = richtung(b1, l1, b2, l2)
    text = f"Luftlinie {n1} → {n2}: {zahl(round(km))} km ({zahl(round(km / 1.609344))} Meilen)"
    if r and km >= 1:      # ausgeschrieben, sonst drehte das Modell die Blickrichtung um („Hamburg liegt … im Süden“)
        text += f", {n2} liegt von {n1} aus Richtung {r}"
    return {"text": text + " (Luftlinie, keine Fahrstrecke)", "wert": round(km, 1), "einheit": "km"}
