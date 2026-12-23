"""Entfernungen im Sonnensystem: genau über ephem, ersatzweise über Kreisbahnen (≈1–2 % Abweichung).

Bahnelemente: NASA/JPL, J2000 (ssd.jpl.nasa.gov/planets/approx_pos.html).
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

AE_KM = 149_597_870.7
BAHNEN = {   # Radius in AE, Umlaufzeit in Tagen, mittlere Länge zu J2000 in Grad
    "merkur": (0.38710, 87.969, 252.25), "venus": (0.72333, 224.701, 181.98), "erde": (1.0, 365.256, 100.46),
    "mars": (1.52368, 686.980, 355.43), "jupiter": (5.20260, 4332.589, 34.35), "saturn": (9.55491, 10759.22, 50.08),
    "uranus": (19.19126, 30708.1, 314.20), "neptun": (30.06896, 60224.7, 304.22),
}
EPHEM_NAMEN = {"merkur": "Mercury", "venus": "Venus", "mars": "Mars", "jupiter": "Jupiter", "saturn": "Saturn",
               "uranus": "Uranus", "neptun": "Neptune", "sonne": "Sun", "mond": "Moon"}
J2000 = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)


def _vektor(name: str, datum):
    if name == "erde":
        return (0.0, 0.0, 0.0)
    import ephem
    k = getattr(ephem, EPHEM_NAMEN[name])()
    k.compute(datum)
    d = float(k.earth_distance) * AE_KM
    ra, dek = float(k.a_ra), float(k.a_dec)
    return (d * math.cos(dek) * math.cos(ra), d * math.cos(dek) * math.sin(ra), d * math.sin(dek))


def entfernung_km(a: str, b: str, wann: datetime) -> float | None:
    """Abstand zweier Körper (inkl. erde, mond, sonne) zum Zeitpunkt wann (UTC)."""
    bekannt = set(EPHEM_NAMEN) | {"erde"}
    if a in bekannt and b in bekannt:
        if a == b:
            return 0.0
        try:
            import ephem
            datum = ephem.Date(wann.astimezone(timezone.utc).replace(tzinfo=None))
            return math.dist(_vektor(a, datum), _vektor(b, datum))
        except Exception:
            pass                                   # weiter mit der Kreisbahn-Näherung
    a2, b2 = ("erde" if a == "mond" else a), ("erde" if b == "mond" else b)
    if a2 not in BAHNEN or b2 not in BAHNEN or a2 == b2:
        return None
    tage = (wann - J2000).total_seconds() / 86400
    r1, r2 = BAHNEN[a2][0] * AE_KM, BAHNEN[b2][0] * AE_KM
    l1 = math.radians((BAHNEN[a2][2] + 360 / BAHNEN[a2][1] * tage) % 360)
    l2 = math.radians((BAHNEN[b2][2] + 360 / BAHNEN[b2][1] * tage) % 360)
    return math.sqrt(r1 ** 2 + r2 ** 2 - 2 * r1 * r2 * math.cos(l2 - l1))
