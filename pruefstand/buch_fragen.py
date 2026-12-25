"""Ein eigenes Buch befragen: Findet die Suche die richtigen Stellen, und was macht das Sprachmodell daraus?

  ~/.venvs/kassandra/bin/python pruefstand/buch_fragen.py ORDNER              fragen im Terminal, leere Zeile beendet
  … buch_fragen.py ORDNER --fragen fragen.txt                                nur die Suche messen, ohne Sprachmodell

Der Ordner enthält Markdown-Dateien, je Abschnitt eine. Die Überschriften am Dateianfang sind Buch, Teil, Kapitel und Titel: Die letzte
gilt als Titel, alle stehen in der Quelle, keine im durchsuchten Text (sonst sähen sich alle Abschnitte ähnlich).
fragen.txt: je Zeile „Frage ;; Teil des Dateinamens“, oder „Frage ;; -“, wenn das Buch darauf keine Antwort hat.
Es wird nichts gespeichert. Die Ausgabe nennt Dateinamen und Werte; Buchtext zeigt sie nur mit --text und in der Antwort des Modells.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import readline  # noqa: F401 – Pfeiltasten und Umlaute beim Tippen
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

BESTE = 5
ALLE_BIS = 600          # bis zu so vielen Abschnitten liest der Reranker das ganze Buch, darüber die ähnlichsten 100
UEBERSCHRIFT = re.compile(r"^#{1,6}\s+(.+?)\s*#*$")
AUFTRAG = ("Beantworte die Frage auf Deutsch und nur aus den Buchauszügen, in eigenen Worten und in Fließtext. Steht die Antwort nicht "
           "darin, sag das klar und ergänze nichts aus eigenem Wissen. Nenne am Ende den Titel des Abschnitts, aus dem sie stammt.")


@dataclass
class Stelle:
    datei: str
    titel: str
    quelle: str
    nr: int
    text: str


def lesen(pfad: Path) -> tuple[list[str], str]:
    """Überschriften am Dateianfang und der Text danach."""
    zeilen = pfad.read_text(encoding="utf-8", errors="replace").splitlines()
    kopf, i = [], 0
    while i < len(zeilen) and (not zeilen[i].strip() or UEBERSCHRIFT.match(zeilen[i])):
        if m := UEBERSCHRIFT.match(zeilen[i]):
            kopf.append(m.group(1).strip("* "))
        i += 1
    return kopf, "\n".join(zeilen[i:]).strip()


def buch_laden(ordner: Path, zerleger) -> list[Stelle]:
    stellen = []
    for pfad in sorted(p for p in ordner.rglob("*") if p.suffix.lower() in (".md", ".txt") and not p.name.startswith(".")):
        kopf, text = lesen(pfad)
        if "copyright" in pfad.stem.lower() or not text or pfad.name.startswith("fragen"):
            continue
        titel = kopf[-1] if kopf else pfad.stem
        for nr, stueck in enumerate(zerleger.zerlegen(text) or [text], 1):
            stellen.append(Stelle(pfad.name, titel, " / ".join(kopf) or pfad.stem, nr, stueck))
    return stellen


async def einbetten(embedding, texte: list[str], stapel: int = 32) -> np.ndarray:
    v = np.asarray([x for i in range(0, len(texte), stapel) for x in await embedding.dicht(texte[i:i + stapel])], dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


async def suchen(frage: str, stellen: list[Stelle], vektoren: np.ndarray, embedding, reranker) -> tuple[list[tuple[int, float]], list[int]]:
    """(Stelle, Bewertung des Rerankers), beste zuerst, und die Reihenfolge des Embeddings."""
    nach_e = [int(i) for i in np.argsort(-(vektoren @ (await einbetten(embedding, [frage]))[0]), kind="stable")]
    auswahl = nach_e if len(stellen) <= ALLE_BIS else nach_e[:100]
    werte = await reranker.bewerten(frage, [f"{stellen[i].titel}: {stellen[i].text}" for i in auswahl])
    return sorted(zip(auswahl, werte), key=lambda x: -x[1]), nach_e


def zeigen(beste, nach_e, stellen, mit_text: bool) -> None:
    for i, w in beste[:BESTE]:
        s = stellen[i]
        print(f"  {w:.3f}  {s.datei}, Abschnitt {s.nr}  (Embedding: Platz {nach_e.index(i) + 1})")
        if mit_text:
            print("         " + " ".join(s.text.split())[:300])


async def antworten(frage: str, beste, stellen, modell) -> str:
    auszuege = "\n\n".join(f"[{stellen[i].quelle}]\n{stellen[i].text}" for i, _ in beste[:BESTE])
    a = await modell.chat([{"role": "system", "content": AUFTRAG},
                           {"role": "user", "content": f"Buchauszüge:\n\n{auszuege}\n\nFrage: {frage}"}], denken="low", max_tokens=1500)
    return a.text.strip()


def fragen_lesen(pfad: Path) -> list[tuple[str, str]]:
    zeilen = [z.strip() for z in pfad.read_text(encoding="utf-8").splitlines()]
    return [tuple(t.strip() for t in z.rsplit(";;", 1)) for z in zeilen if ";;" in z and not z.startswith("#")]


async def messen(fragen, stellen, vektoren, embedding, reranker) -> None:
    print("\nPlatz der ersten richtigen Stelle (Reranker / Embedding), beste Bewertung:")
    gut, zaehlt = 0, 0
    for frage, ziel in fragen:
        beste, nach_e = await suchen(frage, stellen, vektoren, embedding, reranker)
        wert = beste[0][1]
        if ziel == "-":
            print(f"   –  /  –   {wert:.3f}  {frage}   (nicht im Buch, der Wert sollte niedrig sein)")
            continue
        zaehlt += 1
        r = next((n for n, (i, _) in enumerate(beste, 1) if ziel.lower() in stellen[i].datei.lower()), None)
        e = next((n for n, i in enumerate(nach_e, 1) if ziel.lower() in stellen[i].datei.lower()), None)
        gut += r is not None and r <= BESTE
        print(f"  {r or '–':>3} / {e or '–':>3}   {wert:.3f}  {frage}" + ("" if e else f"   (keine Datei mit „{ziel}“)"))
    print(f"\n{gut} von {zaehlt} Fragen: richtige Stelle unter den besten {BESTE}")


async def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("ordner", type=Path)
    p.add_argument("--fragen", type=Path, help="Fragenliste messen statt im Terminal zu fragen")
    p.add_argument("--text", action="store_true", help="Anfang der gefundenen Stellen zeigen")
    p.add_argument("--config", help="Pfad zu kassandra.toml")
    a = p.parse_args()
    from kassandra import config as config_modul
    from kassandra.modell.embedding import Embedding
    from kassandra.modell.reranker import Reranker
    from kassandra.modell.sprachmodell import Sprachmodell
    from kassandra.modell.verbindung import DienstFehler
    from kassandra.wiki.abschnitte import Zerleger, tokenizer_laden
    k = config_modul.lade(a.config, mail_pruefen=False)
    if not a.ordner.is_dir():
        print(f"✗ Ordner nicht gefunden: {a.ordner}")
        return 1
    stellen = buch_laden(a.ordner, Zerleger(tokenizer_laden(k.wiki.tokenizer), 250, 0.0))
    if not stellen:
        print("✗ Keine Markdown- oder Textdateien mit Inhalt gefunden.")
        return 1
    try:
        async with Embedding(k.embedding) as emb, Reranker(k.reranker) as rer, Sprachmodell(k.sprachmodell) as modell:
            beginn = time.monotonic()
            vektoren = await einbetten(emb, [f"{s.titel}: {s.text}" for s in stellen])
            print(f"{len({s.datei for s in stellen})} Dateien, {len(stellen)} Abschnitte, eingebettet in {time.monotonic() - beginn:.1f} s")
            if a.fragen:
                await messen(fragen_lesen(a.fragen), stellen, vektoren, emb, rer)
                return 0
            print("Frag das Buch. Leere Zeile beendet.")
            while True:
                try:
                    frage = (await asyncio.to_thread(input, "\nDu: ")).strip()
                except EOFError:
                    break
                if not frage:
                    break
                beginn = time.monotonic()
                beste, nach_e = await suchen(frage, stellen, vektoren, emb, rer)
                print(f"\nGefunden in {time.monotonic() - beginn:.1f} s:")
                zeigen(beste, nach_e, stellen, a.text)
                print(f"\nBienenelfe:\n{await antworten(frage, beste, stellen, modell)}", flush=True)
    except DienstFehler as e:
        print(f"✗ {e}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
