"""kassandra grammatik <datei> – prüft die Antworten eines früheren Laufs (JSONL aus laeufe/) oder Mitschnitte
(JSON-Dateien oder ein Ordner) nachträglich mit LanguageTool. Ändert nichts, misst nur: wie oft meldet LanguageTool
was, und wäre es nach den Regeln aus [grammatik] korrigiert worden?
"""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from pathlib import Path

from . import config as config_modul
from .modell.languagetool import LanguageTool
from .modell.verbindung import DienstFehler
from .pipeline import grammatik
from .zustand import Zustand


def _antworten(pfad: Path) -> list[tuple[str, str]]:
    """(Kennung, Antwort) aus einer JSONL-Datei, einer Mitschnitt-Datei oder einem Ordner voller Mitschnitte."""
    dateien = sorted(pfad.rglob("*.json")) if pfad.is_dir() else [pfad]
    raus = []
    for datei in dateien:
        if datei.suffix == ".jsonl":
            for zeile in datei.read_text(encoding="utf-8").splitlines():
                if zeile.strip():
                    d = json.loads(zeile)
                    raus.append((d.get("kennung") or d.get("id", "?"), d.get("antwort", "")))
        else:
            d = json.loads(datei.read_text(encoding="utf-8"))
            raus.append((datei.stem, d.get("antwort", "")))
    return [(k, a) for k, a in raus if a]


async def _lauf(k, antworten) -> int:
    k.grammatik.modus = "korrigieren"           # nur gedanklich: zeigt, was korrigiert WÜRDE
    regeln, kategorien, korrigierbar, betroffen = Counter(), Counter(), 0, 0
    async with LanguageTool(k.grammatik) as lt:
        for kennung, antwort in antworten:
            z = Zustand(frage="", antwort=antwort)
            await grammatik.ausfuehren(z, lt, k)
            if z.fehler:
                print(f"✗ {kennung}: {z.fehler[0]}")
                return 1
            if not z.grammatik:
                continue
            betroffen += 1
            for b in z.grammatik:
                regeln[b["regel"]] += 1
                kategorien[b["kategorie"] or "?"] += 1
                korrigierbar += b["korrigiert"]
                print(f"{kennung}: {b['regel']} ({b['kategorie'] or '?'}) „{b['text']}“ → {' | '.join(b['vorschlaege'][:3]) or '–'}"
                      f"{'  (würde korrigiert)' if b['korrigiert'] else ''}")
                print(f"    {b['meldung']}")
    print(f"\n{len(antworten)} Antworten geprüft, {betroffen} mit Befund, {sum(regeln.values())} Befunde, "
          f"davon {korrigierbar} automatisch korrigierbar")
    if regeln:
        print("Regeln: " + ", ".join(f"{r} {n}" for r, n in regeln.most_common()))
        print("Kategorien: " + ", ".join(f"{r} {n}" for r, n in kategorien.most_common()))
    return 0


def ausfuehren(datei: str | None, pfad: str) -> int:
    try:
        k = config_modul.lade(datei, mail_pruefen=False)
    except config_modul.ConfigFehler as e:
        for f in e.fehler:
            print(f"✗ {f}")
        return 1
    p = Path(pfad).expanduser()
    if not p.exists():
        print(f"✗ {p} gibt es nicht.")
        return 1
    antworten = _antworten(p)
    if not antworten:
        print("Keine Antworten gefunden.")
        return 1
    try:
        return asyncio.run(_lauf(k, antworten))
    except DienstFehler as e:
        print(f"✗ {e.meldung}")
        return 1
