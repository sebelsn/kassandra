"""Stichworte, an denen der Kalender freie Tage und Dienst erkennt. Eine einfache Textdatei neben kassandra.toml, die bei
jeder Kalenderfrage neu gelesen wird – ändern, speichern, fertig. Vorlage: kalender-stichworte.beispiel.txt."""

from __future__ import annotations

import logging
import re
from datetime import date
from pathlib import Path

from ..zeit import WOCHENTAGE
from ._feiertage import gesetzlicher_feiertag

log = logging.getLogger(__name__)
DATEI = "kalender-stichworte.txt"
STANDARD = {"frei": ["frei", "Urlaub", "abbummeln", "gesetzlicher Feiertag"], "dienst": ["*schicht", "Schulung*"],
            "immer frei": ["Samstag", "Sonntag", "Feiertage"],
            "abbummeln": ["*bummel*", "Zeitausgleich"], "nachholtag": ["Nachhol*", "Nachhohl*", "nachgeholt"]}
_IMMER_FREI = {t.lower(): i for i, t in enumerate(WOCHENTAGE)} | {"sonnabend": 5, "feiertage": -1}


def pfad(config) -> Path | None:
    datei = getattr(config, "datei", None)
    return Path(datei).parent / DATEI if datei else None


def zerlegen(text: str) -> tuple[dict[str, list[str]], list[str]]:
    """(Stichworte je Abschnitt, Meldungen zu Zeilen, die nicht passen)."""
    aus: dict[str, list[str]] = {"frei": [], "dienst": []}
    for name in ("immer frei", "abbummeln", "nachholtag"):                # ältere Datei ohne den Abschnitt: Standard
        if not re.search(rf"^\s*\[\s*{name.replace(' ', chr(92) + 's+')}\s*\]", text, re.I | re.M):
            aus[name] = STANDARD[name]
    meldungen, abschnitt = [], None
    for nr, zeile in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        z = zeile.split("#", 1)[0].strip()
        if not z:
            continue
        if z.startswith("["):
            abschnitt = " ".join(z.strip("[] ").lower().split())
            if abschnitt not in STANDARD:
                meldungen.append(f"Zeile {nr}: Abschnitt [{abschnitt}] gibt es nicht (nur "
                                 + ", ".join(f"[{a}]" for a in STANDARD) + ")")
                abschnitt = None
            else:
                aus.setdefault(abschnitt, [])
        elif abschnitt is None:
            meldungen.append(f"Zeile {nr}: „{z}“ steht in keinem gültigen Abschnitt")
        elif abschnitt == "immer frei" and z.lower() not in _IMMER_FREI:
            meldungen.append(f"Zeile {nr}: „{z}“ – in [immer frei] gehen nur Wochentage und „Feiertage“")
        elif not re.search(r"\w", z):
            meldungen.append(f"Zeile {nr}: „{z}“ ist kein Stichwort")
        else:
            aus[abschnitt].append(z)
    return aus, meldungen


def laden(config) -> dict[str, list[str]]:
    p = pfad(config)
    if p is None or not p.is_file():
        return STANDARD
    try:
        worte, meldungen = zerlegen(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        log.warning("%s nicht lesbar (%s) – es gelten die Standard-Stichworte", p, e)
        return STANDARD
    for m in meldungen:
        log.warning("%s: %s", DATEI, m)
    return worte


def passt(worte: list[str], text: str) -> bool:
    for w in worte:
        muster = r"\w*".join(re.escape(teil) for teil in " ".join(w.split()).split("*"))
        if re.search(rf"(?<!\w){muster}(?!\w)", " ".join(text.split()), re.I):
            return True
    return False


def art(termin: dict, worte: dict[str, list[str]]) -> str:
    """„dienst“, „frei“ (auch Abbummeln) oder „“ (sonstiger Termin). Dienst geht vor."""
    text = f"{termin['titel']}\n{termin['details']}"
    return "dienst" if passt(worte["dienst"], text) else "frei" if passt(worte["frei"] + worte["abbummeln"], text) else ""


def regel_frei(tag: date, worte: dict[str, list[str]]) -> str:
    """Grund, warum der Tag auch ohne Eintrag frei ist („Wochenende“, „Ostermontag“), oder „“."""
    nummern = {_IMMER_FREI[w.lower()] for w in worte["immer frei"]}
    if -1 in nummern and (name := gesetzlicher_feiertag(tag)):
        return name
    if tag.weekday() in nummern:
        return "Wochenende" if tag.weekday() >= 5 else f"{WOCHENTAGE[tag.weekday()]} immer frei"
    return ""
