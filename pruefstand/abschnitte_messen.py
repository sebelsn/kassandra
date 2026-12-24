"""Wie groß sollen die Abschnitte eines Wikipedia-Artikels sein, und helfen ihre Nachbarn? Misst ohne Sprachmodell.

  ~/.venvs/kassandra/bin/python pruefstand/abschnitte_messen.py [--groessen 100,175,250,350,500] [--einzeln]

Je Frage aus treffer.txt bewertet der Reranker alle Abschnitte des Artikels. Danach wird der Auszug der Reihe nach mit den
besten gefüllt, bis er so viele Tokens hat wie erlaubt. Gezählt wird, ob die Antwort darin steht. Alle Varianten haben also
gleich viel Platz; große Abschnitte oder Nachbarn dürfen ihn nur anders nutzen.

  Nachbarn       zu jedem Treffer kommen der Abschnitt davor und danach
  Überschrift    der Reranker liest die Überschrift über dem Abschnitt mit
  Überlappung    wie bisher in Kassandra (0,2) oder keine
"""

from __future__ import annotations

import argparse
import asyncio
import re
import statistics
import time
from pathlib import Path

PLATZ = (500, 1000, 1500, 2500)


def fragen_lesen(pfad: Path) -> list[tuple[str, str, re.Pattern]]:
    aus = []
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        if zeile.strip() and not zeile.startswith("#"):
            frage, titel, muster = (t.strip() for t in zeile.split(" ;; "))
            aus.append((frage, titel, re.compile(muster, re.I | re.S)))
    return aus


def stellen(text: str, stuecke: list[str]) -> list[tuple[int, int]]:
    """Anfang und Ende jedes Abschnitts im Artikel."""
    aus, ab = [], 0
    for s in stuecke:
        i = text.find(s, ab)
        aus.append((i, i + len(s)))
        ab = i + 1
    return aus


def ueberschrift(text: str, bis: int) -> str:
    """Letzte kurze Zeile ohne Satzzeichen vor dieser Stelle."""
    for zeile in reversed(text[:bis].split("\n")[:-1]):
        z = zeile.strip()
        if 2 < len(z) <= 80 and z[-1] not in ".!?:;,)" and not z[0].islower():
            return z
    return ""


def auszug(text: str, orte: list[tuple[int, int]], reihe: list[int], platz: int, nachbarn: bool, zaehlen) -> list[tuple[int, int]]:
    """Die besten Abschnitte, zusammenhängende zusammengefasst, solange der Platz reicht."""
    drin: set[int] = set()
    fertig: list[tuple[int, int]] = []
    for i in reihe:
        dazu = drin | ({j for j in (i - 1, i, i + 1) if 0 <= j < len(orte)} if nachbarn else {i})
        teile: list[tuple[int, int]] = []
        for j in sorted(dazu):
            a, b = orte[j]
            if teile and (a <= teile[-1][1] or not text[teile[-1][1]:a].strip()):
                teile[-1] = (teile[-1][0], max(b, teile[-1][1]))
            else:
                teile.append((a, b))
        if sum(zaehlen(text[a:b]) for a, b in teile) > platz:
            break
        drin, fertig = dazu, teile
    return fertig


async def messen(aufgaben, reranker, zerleger_bauen, groessen, einzeln=False):
    """aufgaben: (Frage, Artikel, Muster). Gibt je Variante die Trefferquote aus."""
    varianten = [(g, 0.0, kopf) for g in groessen for kopf in (False, True)] + [(500, 0.2, False), (250, 0.2, False)]
    print(f"{len(aufgaben)} Fragen. Spalten: Antwort im Auszug bei so vielen Tokens Platz.\n")
    print(f"{'Größe':>5} {'Überl.':>6} {'Überschr.':>9} {'Nachbarn':>8} | " + " ".join(f"{p:>6}" for p in PLATZ)
          + " | Rang der Antwort | Zeit je Frage")
    for groesse, ueber, kopf in varianten:
        zerleger = zerleger_bauen(groesse, ueber)
        treffer = {(n, p): [] for n in (False, True) for p in PLATZ}
        raenge, zeiten = [], []
        for frage, artikel, muster in aufgaben:
            text = artikel.text
            stuecke = zerleger.zerlegen(text)
            orte = stellen(text, stuecke)
            lesen = [f"{ueberschrift(text, a)}: {s}" if kopf else s for (a, _), s in zip(orte, stuecke)]
            beginn = time.monotonic()
            werte = await reranker.bewerten(f"{artikel.titel}: {frage}", lesen)
            zeiten.append(time.monotonic() - beginn)
            reihe = sorted(range(len(stuecke)), key=lambda i: -werte[i])
            raenge.append(next((r for r, i in enumerate(reihe, 1) if muster.search(stuecke[i])), len(reihe) + 1))
            for nachbarn, platz in treffer:
                teile = auszug(text, orte, reihe, platz, nachbarn, zerleger.zaehlen)
                treffer[nachbarn, platz].append(any(muster.search(text[a:b]) for a, b in teile))
        for nachbarn in (False, True):
            quoten = " ".join(f"{100 * sum(treffer[nachbarn, p]) / len(aufgaben):5.0f}%" for p in PLATZ)
            rest = (f" | Median {statistics.median(raenge):>3.0f}, 1. Platz {sum(r == 1 for r in raenge):>2}"
                    f" | {statistics.mean(zeiten):5.2f} s, max {max(zeiten):.2f}") if not nachbarn else " |"
            print(f"{groesse:>5} {ueber:>6} {'ja' if kopf else '-':>9} {'ja' if nachbarn else '-':>8} | {quoten}{rest}", flush=True)
            if einzeln:
                fehlt = [f for (f, _, _), t in zip(aufgaben, treffer[nachbarn, 1500]) if not t]
                print("      fehlt bei 1500: " + ("; ".join(fehlt) or "nichts"))


def aufgaben_laden(zim, pfad: Path) -> list[tuple]:
    """Nur Fragen, deren Antwort im Artikel steht, aber nicht schon in der Einleitung (die bekommt Kassandra immer)."""
    aufgaben = []
    for frage, titel, muster in fragen_lesen(pfad):
        artikel = zim.titel(titel)
        if artikel is not None and not artikel.text:
            artikel = zim.laden(artikel)
        grund = ("Artikel fehlt" if artikel is None or not artikel.text else "steht nicht im Artikel" if not muster.search(artikel.text)
                 else "steht schon in der Einleitung" if muster.search(artikel.zusammenfassung) else "")
        if grund:
            print(f"ohne: {titel} – {frage} ({grund})")
        else:
            aufgaben.append((frage, artikel, muster))
    return aufgaben


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--groessen", default="100,175,250,350,500")
    p.add_argument("--einzeln", action="store_true", help="je Variante die verfehlten Fragen nennen")
    a = p.parse_args()
    from kassandra import config, wiki
    from kassandra.modell.reranker import Reranker
    from kassandra.wiki.abschnitte import Zerleger
    k = config.lade()
    offen = wiki.oeffnen(k)
    lexikon = offen.laden()
    if lexikon is None:
        raise SystemExit(f"Nachschlagewerk nicht verfügbar: {offen.grund}")
    aufgaben = aufgaben_laden(lexikon.zim, Path(__file__).with_name("treffer.txt"))
    if not aufgaben:
        raise SystemExit("Keine Frage übrig, nichts zu messen.")
    async with Reranker(k.reranker) as reranker:
        await messen(aufgaben, reranker, lambda g, u: Zerleger(lexikon.zerleger.tokenizer, g, u, k.wiki.min_fuellung),
                     [int(g) for g in a.groessen.split(",")], a.einzeln)


if __name__ == "__main__":
    asyncio.run(main())
