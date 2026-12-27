"""astro: Entfernungen, Lichtlaufzeit, Reisezeit, Sonnen- und Mondzeiten, Mondphase, Sternzeichen der Sonne.

Tag oder Zeitraum sind wählbar, der Ort kommt aus der Config.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from . import Kontext, WerkzeugFehler, parameter, werkzeug, zahl
from ._bahnen import EPHEM_NAMEN, entfernung_km
from . import _zeitbezug

C_KMS = 299_792.458
AE_KM = 149_597_870.7
LJ_KM = 9_460_730_472_580.8
ZONE = ZoneInfo("Europe/Berlin")
FERN = {"voyager1": 25_000_000_000, "voyager2": 21_000_000_000, "alpha_centauri": 4.37 * LJ_KM,
        "proxima_centauri": 4.24 * LJ_KM, "andromeda": 2_537_000 * LJ_KM}
GRENZEN = {"mond": (356_000, 407_000), "sonne": (146_900_000, 152_200_000), "mars": (54_600_000, 401_400_000),
           "venus": (38_200_000, 261_000_000), "jupiter": (588_000_000, 968_000_000),
           "saturn": (1_195_000_000, 1_660_000_000)}
_ALIAS = {"moon": "mond", "sun": "sonne", "earth": "erde", "mercury": "merkur", "neptune": "neptun",
          "voyager 1": "voyager1", "voyager 2": "voyager2", "alpha centauri": "alpha_centauri",
          "proxima centauri": "proxima_centauri", "andromedagalaxie": "andromeda", "andromeda galaxy": "andromeda"}
_TIERKREIS = ["Widder", "Stier", "Zwillinge", "Krebs", "Löwe", "Jungfrau", "Waage", "Skorpion",
              "Schütze", "Steinbock", "Wassermann", "Fische"]


def distanz_text(km: float) -> str:
    if km >= LJ_KM:
        lj = km / LJ_KM
        return (f"~{zahl(lj / 1e6, 2)} Millionen Lichtjahre" if lj >= 1e6 else
                f"~{zahl(lj / 1e3, 1)} Tausend Lichtjahre" if lj >= 1e3 else f"~{zahl(lj, 2)} Lichtjahre")
    if km >= 1000 * AE_KM:
        return f"~{zahl(round(km / AE_KM))} AE (Astronomische Einheiten)"
    if km >= 1e9:
        return f"~{zahl(km / 1e9, 2)} Milliarden km"
    if km >= 1e6:
        return f"~{zahl(km / 1e6, 1)} Millionen km"
    return f"~{zahl(round(km))} km"


def dauer_text(s: float) -> str:
    for grenze, teiler, wort, stellen in ((60, 1, "Sekunden", 1), (3600, 60, "Minuten", 1), (86400, 3600, "Stunden", 1),
                                          (31_536_000, 86400, "Tage", 1)):
        if s < grenze:
            return f"{zahl(s / teiler, stellen)} {wort}"
    jahre = s / 31_536_000
    return f"{zahl(round(jahre))} Jahre" if jahre >= 1000 else f"{zahl(jahre, 2)} Jahre"


def _name(text) -> str:
    t = str(text or "").lower().strip()
    return _ALIAS.get(t, t)


def _beobachter(k: Kontext, tag: date):
    import ephem
    cfg = k.config.werkzeuge if k.config else None
    o = ephem.Observer()
    o.lat, o.lon = str(cfg.breite if cfg else 52.52), str(cfg.laenge if cfg else 13.40)
    mitternacht = datetime.combine(tag, datetime.min.time(), ZONE).astimezone(timezone.utc).replace(tzinfo=None)
    o.date = ephem.Date(mitternacht)
    return o


def _uhrzeit(ereignis, tag: date) -> str:
    lokal = ereignis.datetime().replace(tzinfo=timezone.utc).astimezone(ZONE)
    return f"{lokal:%H:%M}" if lokal.date() == tag else "keiner an diesem Tag"


def _sonne(k: Kontext, tag: date) -> list[str]:
    import ephem
    o = _beobachter(k, tag)
    s = ephem.Sun()
    zeilen = []
    try:
        zeilen.append(f"sonnenaufgang: {_uhrzeit(o.next_rising(s), tag)}")
        zeilen.append(f"sonnenuntergang: {_uhrzeit(o.next_setting(s), tag)}")
    except (ephem.AlwaysUpError, ephem.NeverUpError):
        zeilen.append("sonnenaufgang/-untergang: keiner (Polartag oder Polarnacht)")
    s.compute(o)
    laenge = math.degrees(float(ephem.Ecliptic(s).lon)) % 360
    zeilen.append(f"sternzeichen_der_sonne: {_TIERKREIS[int(laenge // 30)]} ({zahl(laenge, 1)}° ekliptikale Länge)")
    return zeilen


def _mond(k: Kontext, tag: date) -> list[str]:
    import ephem
    o = _beobachter(k, tag)
    m, s = ephem.Moon(), ephem.Sun()
    zeilen = []
    for wort, f in (("mondaufgang", o.next_rising), ("monduntergang", o.next_setting)):
        try:
            zeilen.append(f"{wort}: {_uhrzeit(f(m), tag)}")
        except (ephem.AlwaysUpError, ephem.NeverUpError):
            zeilen.append(f"{wort}: keiner")
    o.date = ephem.Date(o.date + 0.5)                    # Phase zur Tagesmitte
    m.compute(o)
    s.compute(o)
    elongation = (math.degrees(float(ephem.Ecliptic(m).lon)) - math.degrees(float(ephem.Ecliptic(s).lon))) % 360
    zeilen.append(f"phase: {m.phase:.0f} % beleuchtet, {'zunehmend' if elongation < 180 else 'abnehmend'}")
    return zeilen


def _pruefen(roh: dict) -> list[str]:
    obj, km = roh.get("_objekt"), roh.get("_km")
    if obj in GRENZEN and km is not None and not GRENZEN[obj][0] <= km <= GRENZEN[obj][1]:
        return [f"{obj}: {km:,.0f} km außerhalb der Plausibilitätsgrenzen"]
    return []


@werkzeug("astro",
          "Astronomische Berechnungen: aktuelle Entfernung von der Erde, Lichtlaufzeit, Reisezeit bei gegebener "
          "Geschwindigkeit; für die Sonne zusätzlich Sonnenauf- und -untergang am Heimatort und Sternzeichen, für den "
          "Mond Mondauf- und -untergang und Mondphase. Bekannte Objekte: mond, sonne, merkur, venus, mars, jupiter, "
          "saturn, uranus, neptun, voyager1, voyager2, alpha_centauri, proxima_centauri, andromeda; 'custom' mit "
          "distance_km. Für eine einfache Entfernungsfrage object2 leer lassen — die Erde ist der Beobachtungspunkt, "
          "'erde' ist nie ein gültiger Wert. object2 nur für den Abstand oder Winkelabstand ZWEIER anderer Körper. "
          "'date' nur für Zeiten oder Phase an einem bestimmten Tag oder in einem Zeitraum; leer = heute.",
          parameter({"object": {"type": "string", "description": "Himmelskörper oder 'custom'"},
                     "object2": {"type": ["string", "null"], "description": "zweiter Körper (mond, sonne, merkur … neptun)"},
                     "distance_km": {"type": ["number", "null"], "description": "Entfernung in km (nur bei object='custom')"},
                     "speed_kmh": {"type": ["number", "null"], "description": "Reisegeschwindigkeit in km/h (optional)"},
                     "date": {"type": ["string", "null"], "description": "für Sonnen-/Mondzeiten: Tag oder Zeitraum in Worten, z. B. 'morgen', '24.12.2026', 'Ende Oktober', 'März 2027'; leer = heute"}}),
          pruefen=_pruefen)
def astro(args: dict, k: Kontext) -> dict:
    obj, obj2 = _name(args.get("object")), _name(args.get("object2"))
    if obj2 == "erde":
        obj2 = ""
    if obj == "erde" and obj2:
        obj, obj2 = obj2, ""
    if obj == "erde" or not obj:
        raise WerkzeugFehler("Die Erde ist der Beobachtungspunkt – bitte ein Ziel angeben, z. B. mond, mars, sonne")
    tag, letzter = _zeitbezug.lesen(str(args["date"]), k.heute) if args.get("date") else (k.heute, k.heute)
    wann = datetime.combine(tag, k.jetzt.time() if tag == k.heute else datetime.min.time().replace(hour=12),
                            ZONE).astimezone(timezone.utc)

    if obj2:
        zeilen = [f"{obj} ↔ {obj2}"]
        if obj in EPHEM_NAMEN and obj2 in EPHEM_NAMEN:
            import ephem
            a, b = getattr(ephem, EPHEM_NAMEN[obj])(), getattr(ephem, EPHEM_NAMEN[obj2])()
            datum = ephem.Date(wann.replace(tzinfo=None))
            a.compute(datum)
            b.compute(datum)
            zeilen.append(f"winkelabstand_am_himmel: {zahl(math.degrees(float(ephem.separation(a, b))), 2)}° "
                          "(Blickwinkel zwischen beiden Objekten, keine Entfernung)")
        km = entfernung_km(obj, obj2, wann)
        if km is not None:
            zeilen += [f"entfernung_zwischen_den_objekten: {distanz_text(km)}", f"lichtlaufzeit: {dauer_text(km / C_KMS)}"]
        if len(zeilen) == 1:
            raise WerkzeugFehler(f"Für „{obj}“ und „{obj2}“ ist weder Winkel noch Abstand berechenbar")
        return {"text": "\n".join(zeilen), "wert": km, "einheit": "km" if km else ""}

    if obj == "custom":
        if not args.get("distance_km"):
            raise WerkzeugFehler("Bei object='custom' muss distance_km angegeben werden")
        km = float(args["distance_km"])
    elif obj in FERN:
        km = FERN[obj]
    else:
        km = entfernung_km("erde", obj, wann)
        if km is None:
            raise WerkzeugFehler(f"Unbekanntes Objekt: {obj}. Bekannt: mond, sonne, merkur … neptun, "
                                 f"{', '.join(FERN)}, custom")
    zeilen = [f"objekt: {obj}", f"entfernung_von_der_erde: {distanz_text(km)} (Stand {tag:%d.%m.%Y})",
              f"lichtlaufzeit: {dauer_text(km / C_KMS)}"]
    if args.get("speed_kmh"):
        v = float(args["speed_kmh"])
        if v <= 0:
            raise WerkzeugFehler("speed_kmh muss größer als 0 sein")
        zeilen.append(f"reisezeit_bei_{zahl(v)}_kmh: {dauer_text(km / v * 3600)}")
    ort = k.config.werkzeuge.heimatort if k.config else "Berlin"
    if obj == "sonne":
        zeilen += [f"ort_und_tag: {ort}, {tag:%d.%m.%Y}", *_sonne(k, tag)]
        if letzter != tag:              # „im Oktober“: Anfang und Ende des Zeitraums
            zeilen += [f"am_ende_des_zeitraums: {letzter:%d.%m.%Y}",
                       *(z for z in _sonne(k, letzter) if z.startswith(("sonnenauf", "sonnenunter")))]
    if obj == "mond":
        zeilen += [f"ort_und_tag: {ort}, {tag:%d.%m.%Y}", *_mond(k, tag)]
    # Sonne und Mond: Gefragt sein kann auch eine Uhrzeit oder die Phase, die Entfernung ist dann nicht „das letzte Ergebnis“
    eindeutig = obj not in ("sonne", "mond")
    return {"text": "\n".join(zeilen), "wert": km if eindeutig else None, "einheit": "km" if eindeutig else "",
            "_objekt": obj, "_km": km}
