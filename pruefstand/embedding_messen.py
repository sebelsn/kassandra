"""Hilft ein Embedding dem Reranker, wenn Kassandra mehrere Artikel ganz liest? Misst ohne Sprachmodell.

  ~/.venvs/kassandra/bin/python pruefstand/embedding_messen.py unix:///run/…/embedding.sock [--artikel 6,15] [--einzeln]

Zu jeder Frage aus treffer.txt kommen neben dem richtigen Artikel die ähnlichsten anderen dazu. Reranker und Embedding bewerten
alle Abschnitte. Verglichen wird, wie oft die Antwort unter den besten fünf ist und ob der richtige Artikel vorn liegt:

  Reranker         wie jetzt in Kassandra
  Embedding        allein
  Vorauswahl N     das Embedding sucht N Abschnitte aus, der Reranker sortiert sie
  Veto             der Reranker sortiert, was das Embedding in die untere Hälfte legt, fällt weg
  Mischung         beide Rangfolgen zählen gleich viel (Reciprocal Rank Fusion)
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import re
import statistics
import time
from pathlib import Path

import numpy as np

BESTE = 5
VORAUSWAHL = (40, 100)


def frage_mit_thema(frage: str, titel: str) -> str:
    """Fragen, die ihren Gegenstand nicht nennen, bekommen ihn vorangestellt, wie bei einer Nachfrage im Gespräch."""
    kern = titel.split(" (")[0].lower()
    return frage if any(w[:5] in frage.lower() for w in kern.split() if len(w) > 3) else f"{titel}: {frage}"


def stichwoerter(frage: str, titel: str) -> list[str]:
    return [titel] + [w for w in re.findall(r"\w+", frage)[1:] if w[0].isupper() and len(w) > 3][:3]


def reihen(r: np.ndarray, e: np.ndarray) -> dict[str, list[int]]:
    """Je Verfahren die Reihenfolge der Abschnitte, beste zuerst."""
    nach_r = [int(i) for i in np.argsort(-r, kind="stable")]
    nach_e = [int(i) for i in np.argsort(-e, kind="stable")]
    rang_r, rang_e = ({i: n for n, i in enumerate(reihe)} for reihe in (nach_r, nach_e))
    aus = {"Reranker": nach_r, "Embedding": nach_e}
    for n in VORAUSWAHL:
        aus[f"Vorauswahl {n}"] = [i for i in nach_r if rang_e[i] < n]
    aus["Veto"] = [i for i in nach_r if rang_e[i] < max(BESTE, len(r) / 2)]
    aus["Mischung"] = sorted(nach_r, key=lambda i: -(1 / (60 + rang_r[i]) + 1 / (60 + rang_e[i])))
    return aus


class Vektoren:
    """Dichte Vektoren, als base64 geholt: Bei Hunderten Texten kostet das Lesen von JSON-Zahlen sonst mehr als das Rechnen."""

    def __init__(self, verbindung, modell: str):
        self.verbindung, self.modell = verbindung, modell

    async def holen(self, texte: list[str]) -> np.ndarray:
        roh = await self.verbindung.post("/v1/embeddings", {"model": self.modell, "input": texte, "encoding_format": "base64"})
        zeilen = [e["embedding"] for e in sorted(roh["data"], key=lambda e: e["index"])]
        v = np.stack([np.frombuffer(base64.b64decode(z), dtype=np.float32) if isinstance(z, str) else np.asarray(z, np.float32)
                      for z in zeilen])
        return v / np.linalg.norm(v, axis=1, keepdims=True)


async def messen(aufgaben, reranker, vektoren, zerleger, einzeln: bool = False) -> None:
    """aufgaben: (Frage, Muster, [richtiger Artikel, andere …])."""
    treffer: dict[str, list[bool]] = {}
    vorn: dict[str, list[bool]] = {}
    raenge: dict[str, list[int]] = {}
    zeit_r, zeit_e, anzahl, ausreisser, zeilen = [], [], [], [], []
    for frage, muster, artikel in aufgaben:
        stuecke = [(a, s) for a, art in enumerate(artikel) for s in zerleger.zerlegen(art.text)]
        texte = [f"{artikel[a].titel}: {s}" for a, s in stuecke]
        beginn = time.monotonic()
        r = np.asarray(await reranker.bewerten(frage, texte))
        mitte = time.monotonic()
        v = await vektoren.holen([frage] + texte)
        zeit_r.append(mitte - beginn)
        zeit_e.append(time.monotonic() - mitte)
        anzahl.append(len(texte))
        gut = {i for i, (a, s) in enumerate(stuecke) if a == 0 and muster.search(s)}
        ordnung = reihen(r, v[1:] @ v[0])
        unten = set(ordnung["Embedding"][len(texte) // 2:])
        ausreisser.append(sum(i in unten for i in ordnung["Reranker"][:BESTE]))
        for name, reihe in ordnung.items():
            treffer.setdefault(name, []).append(bool(gut & set(reihe[:BESTE])))
            vorn.setdefault(name, []).append(stuecke[reihe[0]][0] == 0)
            raenge.setdefault(name, []).append(next((n for n, i in enumerate(reihe, 1) if i in gut), len(texte) + 1))
        zeilen.append(f"  {frage[:70]:<70} {len(texte):>4} | " + " ".join(f"{raenge[n][-1]:>4}" for n in ordnung))
    n = len(aufgaben)
    print(f"\n{n} Fragen, je Frage im Schnitt {statistics.mean(anzahl):.0f} Abschnitte (höchstens {max(anzahl)})")
    print(f"{'Verfahren':<15} | Antwort unter den besten {BESTE} | richtiger Artikel vorn | Antwort auf Platz 1")
    for name in treffer:
        print(f"{name:<15} | {sum(treffer[name]):>16} von {n:<3} | {sum(vorn[name]):>14} von {n:<5} | {sum(x == 1 for x in raenge[name]):>10}")
    print(f"Zeit je Frage: Reranker {statistics.mean(zeit_r):.2f} s (höchstens {max(zeit_r):.2f}), "
          f"Embedding {statistics.mean(zeit_e):.2f} s (höchstens {max(zeit_e):.2f})")
    print(f"Mögliche Ausreißer: {sum(ausreisser)} von {n * BESTE} Spitzenplätzen des Rerankers liegen beim Embedding in der unteren Hälfte.")
    if einzeln:
        print(f"\nPlatz der Antwort je Frage ({', '.join(treffer)}):")
        print("\n".join(zeilen), flush=True)


async def artikel_dazu(frage: str, artikel, zim, reranker, anzahl: int) -> list:
    """Der richtige Artikel und die besten anderen nach ihrer Einleitung."""
    from kassandra.wiki import rangfolge
    from kassandra.zustand import Nachschlag
    liste = await rangfolge.kandidaten(zim, stichwoerter(frage, artikel.titel), 10)
    liste = [k for k in liste if k.artikel.titel != artikel.titel and not k.artikel.begriffsklaerung]
    if not liste:
        return [artikel]
    folge, _ = await rangfolge.einleitungen_bewerten(frage, liste, zim, reranker, Nachschlag(), rangfolge._Uhr({}), "", anzahl - 1)
    return [artikel] + [a for a in folge if not a.begriffsklaerung and a.titel != artikel.titel]


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("adresse", help="Embedding-Dienst, z. B. unix:///run/vllm-embedding/embedding.sock oder http://localhost:8001")
    p.add_argument("--artikel", default="6,15", help="so viele Artikel je Frage lesen")
    p.add_argument("--einzeln", action="store_true", help="Platz der Antwort je Frage zeigen")
    a = p.parse_args()
    from abschnitte_messen import aufgaben_laden
    from kassandra import config, wiki
    from kassandra.modell.reranker import Reranker
    from kassandra.modell.verbindung import Verbindung
    k = config.lade()
    offen = wiki.oeffnen(k)
    lexikon = offen.laden()
    if lexikon is None:
        raise SystemExit(f"Nachschlagewerk nicht verfügbar: {offen.grund}")
    grund = aufgaben_laden(lexikon.zim, Path(__file__).with_name("treffer.txt"))
    if not grund:
        raise SystemExit("Keine Frage übrig, nichts zu messen.")
    adresse = a.adresse if "://" in a.adresse else f"unix://{a.adresse}"
    async with Reranker(k.reranker) as reranker, Verbindung("Embedding", adresse, 60) as verbindung:
        modell = (await verbindung.get("/v1/models"))["data"][0]["id"]
        vektoren = Vektoren(verbindung, modell)
        await vektoren.holen(["warm"])
        print(f"Embedding „{modell}“, Abschnitte zu {k.wiki.abschnitt_tokens} Tokens")
        for anzahl in (int(x) for x in a.artikel.split(",")):
            aufgaben = []
            for frage, artikel, muster in grund:
                frage = frage_mit_thema(frage, artikel.titel)
                aufgaben.append((frage, muster, await artikel_dazu(frage, artikel, lexikon.zim, reranker, anzahl)))
            print(f"\n=== bis zu {anzahl} Artikel je Frage ===", end="")
            await messen(aufgaben, reranker, vektoren, lexikon.zerleger, a.einzeln)


if __name__ == "__main__":
    asyncio.run(main())
