"""Analyse-Stufe: zerlegt die Frage in Thema, Absicht, Gegebenes, Gesuchtes, Typ und benötigte Tools.

Liest:     zustand.frage, .zeit, .gespraechsstand, .vorherige_fragen
Schreibt:  zustand.analyse, ein Schritt „analyse“, ggf. Eingriffe
Ein Fehler (Dienst, kein JSON) lässt zustand.analyse leer und steht im Schritt. Die Pipeline entscheidet,
wie es dann weitergeht.
"""

from __future__ import annotations

from .. import prompts
from ..config import Config
from ..modell.sprachmodell import Sprachmodell
from ..modell.verbindung import DienstFehler
from ..zeit import zeitstempel
from ..zustand import Analyse, Schritt, Zustand

TYPEN = ["frage", "aufgabe", "berechnung", "faktenfrage", "beschreibung", "bewertung", "abschluss"]


def schema(werkzeuge: list[str], max_tools: int) -> dict:
    """absicht, gegeben und unklar liest keine spätere Station: Sie aufzuschreiben hilft dem Modell beim Entscheiden."""
    return {
        "type": "object",
        "properties": {
            "thema": {"type": "string"},
            "absicht": {"type": "string"},
            "begriffe": {"type": "array", "items": {"type": "string"}},
            "gegeben": {"type": "string"},
            "gesucht": {"type": "string"},
            "typ": {"type": "string", "enum": TYPEN},
            "tools": {"type": "array", "items": {"type": "string", "enum": werkzeuge}, "maxItems": max_tools},
            "unklar": {"type": "string"},
            "gegenstaende": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
            "wort": {"type": "string"},
        },
        "required": ["thema", "absicht", "begriffe", "gegeben", "gesucht", "typ", "tools", "unklar", "gegenstaende",
                     "wort"],
        "additionalProperties": False,
    }


def hinweis(z: Zustand, mit_fragen: bool = True) -> str:
    """Kurzer Hinweis auf das bisherige Gespräch, z. B. für Anschlussfragen wie „Und in Kilometern?“.
    mit_fragen=False: ohne vorherige Fragen und letzte Antwort (die Antwortstufe sieht den ganzen Verlauf)."""
    g = z.gespraechsstand
    teile = []
    if g.thema:
        teile.append(f"Vorheriges Thema: {g.thema}")
    if g.letzte_tools:
        teile.append(f"zuletzt genutztes Tool: {', '.join(g.letzte_tools)}")
    if g.begriffe:
        teile.append(f"Begriffe: {', '.join(g.begriffe[:3])}")
    if g.letzter_wert:
        teile.append(f"letztes Ergebnis: {g.letzter_wert}")
    if mit_fragen and g.letzte_antwort:
        teile.append(f'letzte Antwort: "{g.letzte_antwort}"')
    if mit_fragen and z.vorherige_fragen:
        teile.append("Vorherige Fragen: " + " / ".join(f'"{f}"' for f in z.vorherige_fragen[-2:]))
    return f"[{' | '.join(teile)}]" if teile else ""


def nachrichten(z: Zustand, config: Config, werkzeuge: list[str]) -> list[dict]:
    system = prompts.lade("analyse", werkzeuge=", ".join(werkzeuge), max_tools=config.pipeline.max_tools)
    zeilen = [zeitstempel(z.zeit), hinweis(z), z.frage]
    return [{"role": "system", "content": system},
            {"role": "user", "content": "\n".join(t for t in zeilen if t)}]


async def ausfuehren(z: Zustand, modell: Sprachmodell, config: Config, werkzeuge: list[str]) -> None:
    schritt = Schritt("analyse")
    z.schritte.append(schritt)
    pl, an = config.pipeline, config.analyse
    try:
        a = await modell.chat(
            nachrichten(z, config, werkzeuge),
            json_schema=schema(werkzeuge, pl.max_tools), schema_name="analyse",
            denken=None if an.denken == "aus" else an.denken,
            max_tokens=an.max_tokens, temperatur=0.0,
            wiederholungsstrafe=an.wiederholungsstrafe if an.wiederholungsstrafe != 1.0 else None,
            zeitlimit=an.zeitlimit)
    except DienstFehler as e:
        schritt.fehler = e.meldung
        return
    schritt.dauer_ms = a.dauer_s * 1000
    schritt.tokens_prompt, schritt.tokens_antwort = a.tokens_prompt, a.tokens_antwort
    schritt.tokens_pro_s, schritt.denken_zeichen = a.tokens_pro_s, len(a.denken)

    try:
        d = a.json()
        if not isinstance(d, dict):
            raise ValueError("kein JSON-Objekt")
    except ValueError as e:
        schritt.fehler = f"{e}{' (abgeschnitten: max_tokens erreicht)' if a.abgeschnitten else ''}: {a.text[:200]!r}"
        return

    ergebnis = Analyse(
        thema=str(d.get("thema", "")), absicht=str(d.get("absicht", "")),
        begriffe=[str(b) for b in d.get("begriffe") or []],
        gegeben=str(d.get("gegeben", "")), gesucht=str(d.get("gesucht", "")),
        typ=str(d.get("typ", "")), unklar=str(d.get("unklar", "")),
        gegenstaende=[str(g) for g in d.get("gegenstaende") or [] if str(g).strip()],
        wort=" ".join(str(d.get("wort") or "").split()).strip("„“\"'"))

    tools_roh = [str(t) for t in d.get("tools") or []]
    tools = list(dict.fromkeys(t for t in tools_roh if t in werkzeuge))
    if tools != tools_roh:
        z.eingriff("analyse.unbekannte_tools", tools_roh, tools)
    if len(tools) > pl.max_tools:
        z.eingriff("analyse.zu_viele_tools", tools, tools[:pl.max_tools])
        tools = tools[:pl.max_tools]
    ergebnis.tools = tools
    if ergebnis.typ not in TYPEN:
        z.eingriff("analyse.unbekannter_typ", ergebnis.typ, "frage")
        ergebnis.typ = "frage"
    z.analyse = ergebnis
