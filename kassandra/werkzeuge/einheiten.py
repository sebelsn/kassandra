"""convert_unit: feste Einheitenpaare."""

from __future__ import annotations

from . import Kontext, WerkzeugFehler, parameter, werkzeug, zahl

_ALIASE = {
    "gallonen": "gallon", "gallons": "gallon", "gal": "gallon",
    "liters": "liter", "litre": "liter", "litres": "liter", "l": "liter",
    "ounce": "oz", "ounces": "oz", "unze": "oz", "unzen": "oz",
    "pound": "lbs", "pounds": "lbs", "lb": "lbs", "pfund": "lbs",
    "inches": "inch", "zoll": "inch",
    "kilometer": "km", "kilometers": "km", "mile": "miles", "meile": "miles", "meilen": "miles",
    "feet": "ft", "foot": "ft", "fuss": "ft", "fuß": "ft",
    "grad celsius": "celsius", "°c": "celsius", "c": "celsius", "grad fahrenheit": "fahrenheit", "°f": "fahrenheit",
    "f": "fahrenheit", "kilogramm": "kg", "gramm": "g", "meter": "m", "zentimeter": "cm", "milliliter": "ml",
    "kmh": "km/h", "km/std": "km/h", "kilometer pro stunde": "km/h", "kilometer/stunde": "km/h",
    "miles per hour": "mph", "meilen pro stunde": "mph", "mi/h": "mph",
}
_FAKTOREN = {
    ("km", "miles"): 0.621371, ("km", "m"): 1000, ("m", "cm"): 100, ("m", "ft"): 3.28084,
    ("inch", "cm"): 2.54, ("kg", "lbs"): 2.20462, ("kg", "g"): 1000, ("oz", "g"): 28.3495,
    ("liter", "ml"): 1000, ("gallon", "liter"): 3.78541, ("km/h", "mph"): 0.621371,
}


def umrechnen(wert: float, von: str, nach: str) -> float:
    if (von, nach) == ("celsius", "fahrenheit"):
        return wert * 9 / 5 + 32
    if (von, nach) == ("fahrenheit", "celsius"):
        return (wert - 32) * 5 / 9
    if (von, nach) in _FAKTOREN:
        return wert * _FAKTOREN[(von, nach)]
    if (nach, von) in _FAKTOREN:
        return wert / _FAKTOREN[(nach, von)]
    raise WerkzeugFehler(f"{von} → {nach} wird nicht unterstützt – dafür execute_python nutzen")


@werkzeug("convert_unit",
          "Konvertiert zwischen genau diesen Einheitenpaaren (jeweils in beide Richtungen): km↔miles, km↔m, m↔cm, "
          "m↔ft, inch↔cm, kg↔lbs, kg↔g, g↔oz, liter↔ml, liter↔gallon, celsius↔fahrenheit, km/h↔mph. "
          "Einheitennamen: km, m, cm, miles, ft, inch, kg, g, lbs, oz, liter, ml, gallon, celsius, fahrenheit, km/h, mph. "
          "Andere Paare (z. B. Zeiteinheiten) werden nicht unterstützt — dafür execute_python nutzen.",
          parameter({"value": {"type": "number", "description": "Zu konvertierender Wert"},
                     "from_unit": {"type": "string", "description": "Ausgangseinheit, z. B. km, miles, celsius, kg"},
                     "to_unit": {"type": "string", "description": "Zieleinheit, z. B. miles, km, fahrenheit, lbs"}}))
def convert_unit(args: dict, k: Kontext) -> dict:
    wert = float(args["value"])
    von = _ALIASE.get(str(args["from_unit"]).lower().strip(), str(args["from_unit"]).lower().strip())
    nach = _ALIASE.get(str(args["to_unit"]).lower().strip(), str(args["to_unit"]).lower().strip())
    ergebnis = umrechnen(wert, von, nach)
    return {"text": f"{zahl(wert)} {von} = {zahl(ergebnis)} {nach}", "wert": ergebnis, "einheit": nach}
