"""Mit Kassandra im Terminal schreiben und das Gespräch aufzeichnen, z. B. für eine Animation.

  ~/.venvs/kassandra/bin/python pruefstand/gespraech.py

Frage tippen, Enter. Leere Zeile oder Strg+D beendet. Das Gespräch läuft durch dieselbe Schrittkette wie eine Mail, aber mit leerer
Datenbank im Arbeitsspeicher: keine Fakten, keine Erinnerungen, nichts bleibt hängen. Auch der stille Hintergrund (Termine und Wetter
beim Plaudern) ist aus. Kalender und Zeitkonto antworten aber echt, wenn man danach fragt.
Gespeichert wird je Frage das ganze Formular, dazu unter "verlauf" Beginn und Dauer jeder Station in Millisekunden.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import readline  # noqa: F401 – Pfeiltasten und Umlaute beim Tippen
import time
from datetime import datetime
from pathlib import Path

from kassandra import ablauf, wiki
from kassandra import config as config_modul
from kassandra.lauf_befehl import nachschlag_zeilen
from kassandra.memory.datenbank import Datenbank
from kassandra.modell import languagetool
from kassandra.modell.embedding import Embedding
from kassandra.modell.reranker import Reranker
from kassandra.modell.sprachmodell import Sprachmodell
from kassandra.zustand import Zustand

NACH_DER_ANTWORT = ("langzeit_speichern", "themen", "fakten_auto")


async def _mitschreiben(z: Zustand, beginn: float, seit: dict[int, float]) -> None:
    """Merkt sich, wann jede Station im Formular auftaucht, und meldet sie."""
    while True:
        for i, s in enumerate(z.schritte):
            if i not in seit:
                seit[i] = max(0.0, (time.monotonic() - beginn) * 1000 - s.dauer_ms)
                if s.stufe not in NACH_DER_ANTWORT:
                    print(f"  {seit[i] / 1000:5.1f} s  {s.stufe}", flush=True)
        await asyncio.sleep(0.01)


async def _turn(frage: str, k, dienste: dict, db: Datenbank) -> tuple[Zustand, list[dict], float]:
    z = Zustand(frage=frage, gespraech="terminal")
    seit: dict[int, float] = {}
    beginn = time.monotonic()
    uhr = asyncio.create_task(_mitschreiben(z, beginn, seit))
    try:
        await ablauf.beantworten(z, dienste["modell"], k, db, dienste["reranker"], languagetool=dienste["lt"],
                                 embedding=dienste["embedding"], lexikon=dienste["lexikon"])
        await asyncio.sleep(0.03)                    # die letzte Station noch mitnehmen
    finally:
        uhr.cancel()
    verlauf = [{"stufe": s.stufe, "beginn_ms": round(seit.get(i, 0)), "dauer_ms": round(s.dauer_ms)} for i, s in enumerate(z.schritte)]
    fertig = max((v["beginn_ms"] + v["dauer_ms"] for v in verlauf if v["stufe"] not in NACH_DER_ANTWORT), default=0)
    return z, verlauf, fertig


async def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--config", help="Pfad zu kassandra.toml")
    p.add_argument("--ziel", help="Datei für die Aufzeichnung (Standard: gespraech-DATUM.jsonl im Projektordner)")
    a = p.parse_args()
    try:
        k = config_modul.lade(a.config, mail_pruefen=False)
    except config_modul.ConfigFehler as e:
        print("\n".join(f"✗ {f}" for f in e.fehler))
        return 1
    k.regeln.aus = [*k.regeln.aus, "situation"]
    ziel = Path(a.ziel) if a.ziel else Path(__file__).parent.parent / f"gespraech-{datetime.now():%Y%m%d-%H%M%S}.jsonl"
    nummer = 0
    with Datenbank(":memory:") as db:
        async with Sprachmodell(k.sprachmodell) as m, Reranker(k.reranker) as r, languagetool.oeffnen(k.grammatik) as lt, \
                Embedding(k.embedding) as emb, wiki.oeffnen(k) as lex:
            dienste = {"modell": m, "reranker": r, "lt": lt, "embedding": emb, "lexikon": lex}
            print("Schreib Kassandra. Leere Zeile beendet.")
            while True:
                try:
                    frage = (await asyncio.to_thread(input, "\nDu: ")).strip()
                except EOFError:
                    break
                if not frage:
                    break
                print()
                z, verlauf, fertig = await _turn(frage, k, dienste, db)
                nummer += 1
                with open(ziel, "a", encoding="utf-8") as aus:
                    aus.write(json.dumps({"kennung": f"T{nummer}", "verlauf": verlauf, **z.als_dict()}, ensure_ascii=False) + "\n")
                if z.analyse is not None:
                    print(f"\n  {z.analyse.typ}, Gegenstände: {', '.join(z.analyse.gegenstaende) or '–'}, "
                          f"Werkzeuge: {', '.join(z.analyse.tools) or '–'}")
                for zeile in nachschlag_zeilen(z):
                    print(f"  {zeile}")
                for f in z.fehler:
                    print(f"  ✗ {f}")
                print(f"\nKassandra ({fertig / 1000:.1f} s):\n{z.antwort}")
    print(f"\nGespeichert: {ziel}" if nummer else "\nNichts gespeichert.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
