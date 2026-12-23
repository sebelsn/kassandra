"""weather: aktuelles Wetter oder Vorhersage über Open-Meteo, Ortssuche über Nominatim (OpenStreetMap).

Der Niederschlag bekommt eine feste Einordnung. Ohne Ort gilt der Heimatort aus der Config; Zeiträume werden vom Datum der Mail aus berechnet.
"""

from __future__ import annotations

import time
from collections import Counter
from datetime import date, datetime, timedelta

from . import Kontext, WerkzeugFehler, parameter, werkzeug, zahl
from ._netz import json_holen
from ..zeit import WOCHENTAGE
from . import _zeitbezug

URL_ORT = "https://nominatim.openstreetmap.org/search"
URL_WETTER = "https://api.open-meteo.com/v1/forecast"

WMO = {0: "klar", 1: "überwiegend klar", 2: "teilweise bewölkt", 3: "bedeckt", 45: "neblig", 48: "Reifnebel",
       51: "leichter Nieselregen", 53: "Nieselregen", 55: "starker Nieselregen",
       56: "leichter gefrierender Nieselregen", 57: "gefrierender Nieselregen",
       61: "leichter Regen", 63: "Regen", 65: "starker Regen", 66: "leichter gefrierender Regen",
       67: "gefrierender Regen", 71: "leichter Schneefall", 73: "Schneefall", 75: "starker Schneefall",
       77: "Schneegriesel", 80: "leichte Regenschauer", 81: "Regenschauer", 82: "starke Regenschauer",
       85: "leichte Schneeschauer", 86: "starke Schneeschauer", 95: "Gewitter", 96: "Gewitter mit Hagel",
       99: "starkes Gewitter mit Hagel"}
_NASS = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86}
GRENZEN = {"temperatur": (-70.0, 60.0), "wind": (0.0, 400.0)}

_orte: dict[str, tuple[float, float, str]] = {}           # Ortssuche: Nominatim bittet um Zwischenspeichern
_aktuell: dict[str, tuple[float, dict]] = {}              # aktuelles Wetter je Ort, kurz gültig


def einordnung(menge_mm, wahrscheinlichkeit) -> str:
    """Feste Einordnung; Wahrscheinlichkeit und Menge sind getrennte Aussagen (eigene Grenzen, keine amtlichen)."""
    teile = []
    if wahrscheinlichkeit is not None:
        p = float(wahrscheinlichkeit)
        teile.append("Niederschlag unwahrscheinlich" if p < 20 else
                     "Niederschlag möglich" if p < 60 else "Niederschlag wahrscheinlich")
    if menge_mm is not None:
        m = float(menge_mm)
        teile.append("erwartete Menge: " + ("keine" if m < 0.1 else "sehr gering" if m < 1 else "gering" if m < 5
                                            else "mäßig" if m < 15 else "groß"))
    return "; ".join(teile)


def beschreibung(code, menge_mm, wahrscheinlichkeit) -> str:
    """Tagescode = schlimmste Stunde. Regen-Code ohne Menge und unter 20 % gilt als „bewölkt“."""
    # Regel: wetter.regencode
    if code in _NASS and menge_mm is not None and wahrscheinlichkeit is not None \
            and float(menge_mm) < 0.1 and float(wahrscheinlichkeit) < 20:
        return "bewölkt"
    return WMO.get(code, f"Code {code}")


async def ort_finden(name: str) -> tuple[float, float, str]:
    schluessel = name.strip().lower()
    if schluessel not in _orte:
        treffer = await json_holen(URL_ORT, {"q": name, "format": "json", "limit": 1}, dienst="Ortssuche")
        if not treffer:
            raise WerkzeugFehler(f"Ort „{name}“ nicht gefunden")
        t = treffer[0]
        _orte[schluessel] = (float(t["lat"]), float(t["lon"]), t.get("display_name", name).split(",")[0])
    return _orte[schluessel]


def _fehler_des_dienstes(antwort) -> None:
    if isinstance(antwort, dict) and antwort.get("error"):
        raise WerkzeugFehler(f"Wetterdienst meldet: {antwort.get('reason') or 'unbekannter Fehler'}")


def _wert(liste, i):
    return liste[i] if isinstance(liste, list) and i < len(liste) else None


def _z(x) -> str:
    """Messwert mit deutschem Komma, „?“ wenn er fehlt."""
    return "?" if x is None else zahl(float(x), 1)


async def _vorhersage(breite, laenge, name, von: date, bis: date) -> dict:
    tage = await json_holen(URL_WETTER, {
        "latitude": breite, "longitude": laenge, "timezone": "auto",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,wind_speed_10m_max,"
                 "precipitation_sum,precipitation_probability_max",
        "start_date": von.isoformat(), "end_date": bis.isoformat()}, dienst="Wetterdienst")
    _fehler_des_dienstes(tage)
    d = tage.get("daily") or {}
    if not d.get("time"):
        raise WerkzeugFehler(f"Keine Vorhersage für {von:%d.%m.%Y}–{bis:%d.%m.%Y} verfügbar")
    zeilen, werte = [], []
    for i, tag in enumerate(d["time"]):
        menge, p = _wert(d.get("precipitation_sum"), i), _wert(d.get("precipitation_probability_max"), i)
        tmin, tmax = _wert(d.get("temperature_2m_min"), i), _wert(d.get("temperature_2m_max"), i)
        wind = _wert(d.get("wind_speed_10m_max"), i)
        t = date.fromisoformat(tag)
        text = f"{WOCHENTAGE[t.weekday()]} {t:%d.%m.}: {beschreibung(_wert(d.get('weather_code'), i), menge, p)}, " \
               f"{_z(tmin)} bis {_z(tmax)} °C, Wind bis {_z(wind)} km/h, Niederschlag {_z(menge)} mm"
        if p is not None:
            text += f", Regenwahrscheinlichkeit {p} %"
        if e := einordnung(menge, p):
            text += f" — Einordnung: {e}"
        zeilen.append(text)
        werte.append({"temperatur": [tmin, tmax], "wind": [wind]})
    kopf = f"{name}, Vorhersage für {von:%d.%m.%Y}" + (f" bis {bis:%d.%m.%Y}" if bis != von else "") + ":"
    return {"text": "\n".join([kopf, *zeilen]), "_werte": werte}


async def _jetzt(breite, laenge, name) -> dict:
    w = await json_holen(URL_WETTER, {
        "latitude": breite, "longitude": laenge, "timezone": "auto", "forecast_days": 1,
        "current": "weather_code,temperature_2m,apparent_temperature,precipitation,wind_speed_10m",
        "daily": "precipitation_probability_max,sunrise,sunset"}, dienst="Wetterdienst")
    _fehler_des_dienstes(w)
    c, d = w.get("current") or {}, w.get("daily") or {}
    if c.get("temperature_2m") is None and c.get("weather_code") is None:
        raise WerkzeugFehler("Wetterdienst lieferte keine aktuellen Daten")
    p = _wert(d.get("precipitation_probability_max"), 0)
    teile = [f"{name}, jetzt: {WMO.get(c.get('weather_code'), '?')}", f"{_z(c.get('temperature_2m'))} °C"]
    if c.get("apparent_temperature") is not None:
        teile.append(f"gefühlt {_z(c['apparent_temperature'])} °C")
    if c.get("wind_speed_10m") is not None:
        teile.append(f"Wind {_z(c['wind_speed_10m'])} km/h")
    if p is not None:
        teile.append(f"Regenwahrscheinlichkeit heute {p} % ({einordnung(None, p)})")
    for schluessel, wort in (("sunrise", "Sonnenaufgang"), ("sunset", "Sonnenuntergang")):
        if zeit := (_wert(d.get(schluessel), 0) or "")[-5:]:
            teile.append(f"{wort} {zeit}")
    return {"text": ", ".join(teile),
            "_werte": [{"temperatur": [c.get("temperature_2m")], "wind": [c.get("wind_speed_10m")]}]}


SPAETESTER_BEGINN = 20         # Uhr: im Sommer beginnt die „Nacht“ spätestens hier, auch wenn es noch hell ist
NACH_AUFGANG = timedelta(hours=1)   # am kältesten ist es meist kurz nach Sonnenaufgang


def nachtfenster(jetzt: datetime, untergang_heute: datetime | None, aufgang_heute: datetime | None,
                 aufgang_morgen: datetime | None) -> tuple[datetime, datetime]:
    """Die Nacht nach der Sonne: von Sonnenuntergang (spätestens 20 Uhr) bis Sonnenaufgang + 1 Stunde.

    Hintergrund: Die übliche Konvention 18–06 UTC verpasst oft den echten Tiefstwert, weil es kurz nach
    Sonnenaufgang am kältesten ist. Nach Mitternacht gilt der Rest der laufenden Nacht. Ohne Sonnenzeiten
    (Polartag/-nacht) gilt fest 18 bis 8 Uhr. Alle Zeiten in Ortszeit des gefragten Orts.
    """
    stunde = jetzt.replace(minute=0, second=0, microsecond=0)
    if aufgang_heute and jetzt < aufgang_heute + NACH_AUFGANG:          # nach Mitternacht, noch Nacht
        return stunde, aufgang_heute + NACH_AUFGANG
    if not (untergang_heute and aufgang_morgen):
        beginn = stunde.replace(hour=18)
        return max(beginn, stunde), (stunde + timedelta(days=1)).replace(hour=8)
    beginn = min(untergang_heute, stunde.replace(hour=SPAETESTER_BEGINN)).replace(minute=0)
    return max(beginn, stunde), aufgang_morgen + NACH_AUFGANG


def _zeitpunkt(text) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


async def _nacht(breite, laenge, name, jetzt: datetime) -> dict:
    from datetime import timezone
    from zoneinfo import ZoneInfo
    heute = jetzt.date()
    w = await json_holen(URL_WETTER, {
        "latitude": breite, "longitude": laenge, "timezone": "auto",
        "hourly": "temperature_2m,precipitation,precipitation_probability,weather_code,wind_speed_10m",
        "daily": "sunrise,sunset",
        "start_date": heute.isoformat(), "end_date": (heute + timedelta(days=1)).isoformat()}, dienst="Wetterdienst")
    _fehler_des_dienstes(w)
    # Zeit der Mail (Berlin) in die Ortszeit des gefragten Orts umrechnen
    versatz = timedelta(seconds=int(w.get("utc_offset_seconds") or 0))
    mit_zone = jetzt if jetzt.tzinfo else jetzt.replace(tzinfo=ZoneInfo("Europe/Berlin"))
    jetzt_ort = (mit_zone.astimezone(timezone.utc) + versatz).replace(tzinfo=None)
    d = w.get("daily") or {}
    auf = [_zeitpunkt(t) for t in d.get("sunrise") or []] + [None, None]
    unter = [_zeitpunkt(t) for t in d.get("sunset") or []] + [None]
    beginn, ende = nachtfenster(jetzt_ort, unter[0], auf[0], auf[1])

    h = w.get("hourly") or {}
    stunden = []
    for i, zeit in enumerate(h.get("time") or []):
        t = datetime.fromisoformat(zeit)
        if beginn <= t <= ende:
            stunden.append({"zeit": t, "temp": _wert(h.get("temperature_2m"), i), "menge": _wert(h.get("precipitation"), i),
                            "p": _wert(h.get("precipitation_probability"), i), "code": _wert(h.get("weather_code"), i),
                            "wind": _wert(h.get("wind_speed_10m"), i)})
    temps = [s for s in stunden if s["temp"] is not None]
    if not temps:
        raise WerkzeugFehler("Keine Stundenwerte für die Nacht verfügbar")
    kalt, warm = min(temps, key=lambda s: s["temp"]), max(temps, key=lambda s: s["temp"])
    menge = round(sum(s["menge"] or 0 for s in stunden), 1)
    p = max((s["p"] for s in stunden if s["p"] is not None), default=None)
    codes = Counter(s["code"] for s in stunden if s["code"] is not None)
    wind = max((s["wind"] for s in stunden if s["wind"] is not None), default=None)
    vorherrschend = beschreibung(codes.most_common(1)[0][0], menge, p) if codes else "?"
    sonne = ""
    if unter[0] and auf[1] and beginn.date() == heute:
        sonne = f"Sonnenuntergang {unter[0]:%H:%M}, Sonnenaufgang {auf[1]:%H:%M}; "
    elif auf[0]:
        sonne = f"Sonnenaufgang {auf[0]:%H:%M}; "
    text = (f"{name}, Nacht vom {beginn:%d.%m.} auf {ende:%d.%m.} ({sonne}stündliche Vorhersage {beginn:%H:%M}–{ende:%H:%M} Uhr): "
            f"überwiegend {vorherrschend}, tiefste Temperatur {_z(kalt['temp'])} °C gegen {kalt['zeit']:%H:%M} Uhr, "
            f"höchste {_z(warm['temp'])} °C, Niederschlag zusammen {_z(menge)} mm")
    if p is not None:
        text += f", höchste Regenwahrscheinlichkeit {p} %"
    if wind is not None:
        text += f", Wind bis {_z(wind)} km/h"
    if e := einordnung(menge, p):
        text += f" — Einordnung: {e}"
    return {"text": text, "_werte": [{"temperatur": [kalt["temp"], warm["temp"]], "wind": [wind]}]}


async def stunden(ort: str, von: date, bis: date) -> tuple[str, list[dict]]:
    """(Ortsname, stündliche Vorhersage) in Ortszeit, für Wochenmail und Lage."""
    breite, laenge, name = await ort_finden(ort)
    w = await json_holen(URL_WETTER, {
        "latitude": breite, "longitude": laenge, "timezone": "auto",
        "hourly": "temperature_2m,precipitation,precipitation_probability,weather_code,wind_gusts_10m",
        "start_date": von.isoformat(), "end_date": bis.isoformat()}, dienst="Wetterdienst")
    _fehler_des_dienstes(w)
    h = w.get("hourly") or {}
    return name, [{"zeit": datetime.fromisoformat(z), "temp": _wert(h.get("temperature_2m"), i),
                   "menge": _wert(h.get("precipitation"), i) or 0.0, "p": _wert(h.get("precipitation_probability"), i) or 0,
                   "code": _wert(h.get("weather_code"), i), "boeen": _wert(h.get("wind_gusts_10m"), i) or 0.0}
                  for i, z in enumerate(h.get("time") or [])]


def _plausibel(roh: dict) -> list[str]:
    warnungen = []
    for tag in roh.get("_werte", []):
        for groesse, werte in tag.items():
            lo, hi = GRENZEN[groesse]
            for x in werte:
                if x is not None and not lo <= float(x) <= hi:
                    warnungen.append(f"{groesse} {x} außerhalb {lo}–{hi}")
    return warnungen


_DAHEIM = {"heimatort", "wohnort", "zuhause", "zu hause", "daheim", "hier", "bei mir"}
VORHERSAGE_TAGE = 15            # Open-Meteo liefert heute und 15 weitere Tage, danach Fehler 400

_JETZT = {"", "jetzt", "aktuell", "gerade", "momentan", "derzeit"}
_NACHT = {"heute nacht", "nacht", "diese nacht", "kommende nacht", "nachts", "in der nacht"}


@werkzeug("weather",
          "Ruft das aktuelle Wetter oder eine Wettervorhersage für einen Ort ab (Vorhersage bis etwa 14 Tage). "
          "Die Zeitangabe steht in 'zeitraum' so, wie der Nutzer sie nennt – das Werkzeug rechnet das Datum selbst aus.",
          parameter({"city": {"type": ["string", "null"], "description": "Ort auf Deutsch oder Englisch; leer = Heimatort"},
                     "zeitraum": {"type": ["string", "null"], "description":
                                  "Zeitangabe in Worten, z. B. 'heute', 'morgen', 'übermorgen', 'Dienstag', 'Wochenende', "
                                  "'nächste Woche', '24.12.', '24.12. bis 26.12.'. 'heute Nacht' liefert Tiefstwert und "
                                  "Niederschlag der kommenden Nacht (für Frost, wie kalt es nachts wird). "
                                  "Leer = aktuelles Wetter jetzt"}}),
          pruefen=_plausibel)
async def weather(args: dict, k: Kontext) -> dict:
    cfg = k.config.werkzeuge if k.config else None
    angabe = " ".join(str(args.get("zeitraum") or "").replace("_", " ").split())
    klein = angabe.lower()
    if klein not in _JETZT | _NACHT:                       # vor der Ortssuche: eine unklare Angabe kostet kein Netz
        von, bis = _zeitbezug.lesen(angabe, k.heute)
        grenze = k.heute + timedelta(days=VORHERSAGE_TAGE)
        if von > grenze:                # Regel: wetter.grenze
            return {"text": f"Für {angabe} gibt es noch keine Vorhersage. Sie reicht nur bis {WOCHENTAGE[grenze.weekday()]}, "
                            f"{grenze:%d.%m.%Y}."}
    ort = (args.get("city") or "").strip()
    if ort.lower() in _DAHEIM:      # Regel: wetter.heimatort
        ort = ""
    ort = ort or k.heimatort or (cfg.heimatort if cfg else "Berlin")
    breite, laenge, name = await ort_finden(ort)
    if klein in _NACHT:
        return await _nacht(breite, laenge, name, k.jetzt)
    if klein in _JETZT:
        frisch = cfg.wetter_cache_s if cfg else 3600
        gemerkt = _aktuell.get(name)
        if gemerkt and time.time() - gemerkt[0] < frisch:
            return gemerkt[1]
        roh = await _jetzt(breite, laenge, name)
        _aktuell[name] = (time.time(), roh)
        return roh
    roh = await _vorhersage(breite, laenge, name, von, min(bis, grenze))
    if bis > grenze:
        roh["text"] += f"\nAb {grenze + timedelta(days=1):%d.%m.%Y} gibt es noch keine Vorhersage."
    return roh
