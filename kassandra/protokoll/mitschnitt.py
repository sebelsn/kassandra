"""Mitschnitt: das ganze Formular einer beantworteten Mail als eine JSON-Datei, damit sich jede Antwort
Schritt für Schritt nachvollziehen lässt (welche Analyse, welche Werkzeuge, welcher Kontext, welche Eingriffe).

Ablage: <datenordner>/mitschnitte/<JJJJ-MM>/<JJJJMMTT-HHMMSS>-<id>.json; ältere als [protokoll] aufbewahren_tage
werden beim Start des Dienstes gelöscht.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from ..config import Config
from ..zustand import Zustand


def ordner(k: Config) -> Path:
    return k.datenordner / "mitschnitte"


def schreiben(z: Zustand, k: Config, mail: dict | None = None) -> Path | None:
    if not k.protokoll.mitschnitt:
        return None
    ziel = ordner(k) / f"{z.zeit:%Y-%m}" / f"{z.zeit:%Y%m%d-%H%M%S}-{z.id}.json"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    daten = {"mail": mail or {}, **z.als_dict()}
    ziel.write_text(json.dumps(daten, ensure_ascii=False, indent=2), encoding="utf-8")
    return ziel


def aufraeumen(k: Config) -> int:
    """Mitschnitte älter als aufbewahren_tage löschen (0 = nie). Rückgabe: Anzahl gelöschter Dateien."""
    tage = k.protokoll.aufbewahren_tage
    if tage <= 0 or not ordner(k).is_dir():
        return 0
    grenze, n = time.time() - tage * 86400, 0
    for datei in ordner(k).glob("*/*.json"):
        if datei.stat().st_mtime < grenze:
            datei.unlink(missing_ok=True)
            n += 1
    for unter in ordner(k).iterdir():
        if unter.is_dir() and not any(unter.iterdir()):
            unter.rmdir()
    return n
