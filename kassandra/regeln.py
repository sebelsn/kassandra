"""Verzeichnis der Sonderregeln (regeln.toml) und der Befehl  kassandra regeln.

Material-Regeln sind im Code mit „# Regel: …“ markiert, Eingriffe über zustand.eingriff(…), Regeln der
Antwortstufe über ihre Datei in prompts/regeln/. tests/test_regeln.py hält Verzeichnis und Code deckungsgleich.
"""

from __future__ import annotations

import json
import time
import tomllib
from collections import Counter
from functools import lru_cache
from pathlib import Path

from . import prompts

DATEI = Path(__file__).resolve().parent.parent / "regeln.toml"
OHNE_REGEL = "ohne-regel"
ARTEN = {"eingriff": "Eingriffe in Ablauf und Antwort", "material": "Darstellung im Material",
         "prompt": "Regeln der Antwortstufe"}
# Obergrenze in Wörtern. Ist sie erreicht, muss für Neues etwas Altes weichen.
GRENZEN = {"analyse": 1050, "werkzeuge": 300, "persona": 230, "wochenmail": 170, "regeln (zusammen)": 1000}


@lru_cache(maxsize=None)
def verzeichnis() -> dict[str, dict]:
    with open(DATEI, "rb") as f:
        roh = tomllib.load(f)
    return {name: eintrag for name, eintrag in roh.items()}


def aktiv(config, name: str) -> bool:
    return config is None or name not in config.regeln.aus


def abschaltbar() -> set[str]:
    return {name for name, r in verzeichnis().items() if r["schalter"] == OHNE_REGEL}


def woerter() -> dict[str, int]:
    zahl = {name: len(prompts.roh(name).split()) for name in ("analyse", "werkzeuge", "persona", "wochenmail")}
    zahl["regeln (zusammen)"] = sum(len(prompts.roh(f"regeln/{name}").split())
                                    for name, r in verzeichnis().items() if r["art"] == "prompt")
    return zahl


def zaehlen(ordner: Path, tage: int) -> tuple[Counter, int]:
    """Wie oft jede Regel in den Mitschnitten der letzten Tage vorkam, und wie viele Mails das waren."""
    zaehler, mails, grenze = Counter(), 0, time.time() - tage * 86400
    for datei in ordner.glob("*/*.json"):
        try:
            if datei.stat().st_mtime < grenze:
                continue
            z = json.loads(datei.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        mails += 1
        zaehler.update({e["regel"] for e in z.get("eingriffe", [])} | set(z.get("regeln", [])))
    return zaehler, mails


def ausfuehren(datei, tage: int = 30, kurz: bool = False) -> int:
    from . import config as config_modul
    from .protokoll import mitschnitt
    try:
        k = config_modul.lade(datei, mail_pruefen=False)
    except config_modul.ConfigFehler as e:
        for f in e.fehler:
            print(f"✗ {f}")
        return 1
    zaehler, mails = zaehlen(mitschnitt.ordner(k), tage)
    print(f"Sonderregeln, gezählt in {mails} Mails der letzten {tage} Tage\n")
    for art, titel in ARTEN.items():
        eintraege = {n: r for n, r in verzeichnis().items() if r["art"] == art}
        print(f"{titel} ({len(eintraege)})")
        for name, r in sorted(eintraege.items(), key=lambda x: (-zaehler[x[0]], x[0])):
            anzahl = "   –" if art == "material" else f"{zaehler[name]:3}×"
            zusatz = "  [AUS]" if not aktiv(k, name) else ""
            print(f"  {anzahl} {name}{zusatz}  {r['tut']}")
            if not kurz:
                print(f"         warum: {r['warum']}")
                print(f"         Beleg: {', '.join(r['beleg']) or 'keiner'}; abschalten: "
                      f"{'--ohne-regel ' + name if r['schalter'] == OHNE_REGEL else r['schalter'] or 'nein'}")
        print()
    print("Länge der Prompts in Wörtern")
    for name, n in woerter().items():
        print(f"  {n:5} von {GRENZEN[name]:5}  {name}")
    ohne = [n for n, r in verzeichnis().items() if not r["beleg"] and r["schalter"] == OHNE_REGEL]
    print(f"\nAbschaltbar und ohne Beleg, also Kandidaten zum Prüfen: {', '.join(ohne) or 'keine'}")
    return 0
