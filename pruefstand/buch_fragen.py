"""Ein eigenes Buch befragen: Findet die Suche die richtigen Stellen, und was macht das Sprachmodell daraus?

  ~/.venvs/kassandra/bin/python pruefstand/buch_fragen.py ORDNER              fragen im Terminal, leere Zeile beendet
  … buch_fragen.py ORDNER --fragen fragen.txt                                nur die Suche messen, ohne Sprachmodell

Der Ordner enthält ein EPUB oder Markdown-Dateien. Ein EPUB wird an seinen Überschriften in Abschnitte zerlegt; Kopierschutz umgeht das
Werkzeug nicht. Bei Markdown gilt: je Abschnitt eine Datei. Die Überschriften am Dateianfang sind Buch, Teil, Kapitel und Titel: Die letzte
gilt als Titel, alle stehen in der Quelle, keine im durchsuchten Text (sonst sähen sich alle Abschnitte ähnlich).
fragen.txt: je Zeile „Frage ;; Teil des Dateinamens (Markdown) oder der Überschriften (EPUB)“, „Frage ;; -“, wenn das Buch darauf keine Antwort hat,
oder „Frage ;; ?“, um nur zu sehen, was gefunden wird.
Ein Fragenkatalog (fragen/pool.md) zeigt, bei wie vielen gewöhnlichen Fragen sich die Bücher melden würden.
Es wird nichts gespeichert. Die Ausgabe nennt Dateinamen und Werte; Buchtext zeigt sie nur mit --text und in der Antwort des Modells.
"""

from __future__ import annotations

import argparse
import asyncio
import posixpath
import re
import readline  # noqa: F401 – Pfeiltasten und Umlaute beim Tippen
import time
import warnings
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

import numpy as np

BESTE = 5
ALLE_BIS = 600          # bis zu so vielen Abschnitten liest der Reranker das ganze Buch, darüber die ähnlichsten 100
UEBERSCHRIFT = re.compile(r"^#{1,6}\s+(.+?)\s*#*$")
OHNE = re.compile(r"^((copyright|impressum|inhalt|inhaltsverzeichnis|index|stichwortverzeichnis|cover|titel)\s*$|rechtliche hinweise|"
                  r"nutzungs- und verwertungsrechte|hinweise zur benutzung|über (dieses|das) e-?book)", re.I)
KENNUNG = re.compile(r"\b[a-z0-9]{4}(-[a-z0-9]{4}){3}\b")          # Wasserzeichen des Käufers, gehört nicht in die Suche
AUFTRAG = ("Beantworte die Frage auf Deutsch und nur aus den Buchauszügen, in eigenen Worten und in Fließtext. Steht die Antwort nicht "
           "darin, sag das klar und ergänze nichts aus eigenem Wissen. Schreib natürliches, flüssiges Deutsch. Nenne am Ende den Titel des "
           "Abschnitts, aus dem sie stammt.")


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


def epub_lesen(pfad: Path) -> list[tuple[list[str], str]]:
    """(Überschriften bis hierher, Text) je Abschnitt, in der Reihenfolge des Buchs."""
    from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
    warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)      # EPUB ist XHTML, der HTML-Leser kommt damit zurecht
    with zipfile.ZipFile(pfad) as z:
        namen = set(z.namelist())
        if "META-INF/encryption.xml" in namen and b"font" not in z.read("META-INF/encryption.xml").lower():
            raise ValueError("Das Buch ist verschlüsselt (Kopierschutz) und lässt sich so nicht lesen.")
        opf = BeautifulSoup(z.read("META-INF/container.xml"), "html.parser").find("rootfile")["full-path"]
        paket = BeautifulSoup(z.read(opf), "html.parser")
        dateien = {i["id"]: i for i in paket.find_all("item")}
        weg: list[tuple[int, str]] = []
        abschnitte: list[tuple[list[str], list[str]]] = []
        for verweis in paket.find_all("itemref"):
            eintrag = dateien.get(verweis.get("idref"))
            if eintrag is None or "nav" in (eintrag.get("properties") or "").split():
                continue
            name = posixpath.normpath(posixpath.join(posixpath.dirname(opf), unquote(eintrag["href"])))
            if name not in namen:
                continue
            seite = BeautifulSoup(z.read(name), "html.parser")
            for weg_damit in seite.find_all(["script", "style", "nav", "head"]):
                weg_damit.decompose()
            for e in seite.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre", "table", "dt", "dd", "figcaption"]):
                if e.find_parent(["li", "table", "pre", "figcaption"]) or (e.name == "p" and e.find_parent("dd")):
                    continue                                          # steht schon im Text des äußeren Elements
                text = e.get_text() if e.name == "pre" else " ".join(e.get_text(" ").split())
                if not text.strip():
                    continue
                if e.name[0] == "h":
                    stufe = int(e.name[1])
                    weg = [(s, t) for s, t in weg if s < stufe] + [(stufe, text)]
                    abschnitte.append(([t for _, t in weg], []))
                elif not KENNUNG.search(text):
                    if not abschnitte:
                        abschnitte.append(([], []))
                    abschnitte[-1][1].append(f"- {text}" if e.name == "li" else text)
    return [(kopf, "\n\n".join(teile)) for kopf, teile in abschnitte if teile and not any(OHNE.match(t) for t in kopf)]


def buch_laden(ordner: Path, zerleger) -> list[Stelle]:
    stellen = []
    buecher = sorted({p.resolve() for p in ordner.rglob("[!.]*.epub")})          # Symlinks zählen nicht doppelt
    for pfad in buecher:
        for kopf, text in epub_lesen(pfad):
            if len(buecher) > 1:
                kopf = [pfad.stem.replace("_", " ")] + kopf
            titel = kopf[-1] if kopf else "Anfang"
            quelle = " / ".join(kopf) or "Anfang"
            for nr, stueck in enumerate(zerleger.zerlegen(text) or [text], 1):
                stellen.append(Stelle(quelle, titel, quelle, nr, stueck))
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
    gewaehlt = sorted(i for i, _ in beste[:BESTE])               # in der Reihenfolge des Buchs, nicht nach Bewertung
    auszuege = "\n\n".join(f"[{stellen[i].quelle}]\n{stellen[i].text}" for i in gewaehlt)
    a = await modell.chat([{"role": "system", "content": AUFTRAG},
                           {"role": "user", "content": f"Buchauszüge:\n\n{auszuege}\n\nFrage: {frage}"}], denken="low", max_tokens=1500)
    return a.text.strip()


def fragen_lesen(pfad: Path) -> list[tuple[str, str]]:
    zeilen = [z.strip() for z in pfad.read_text(encoding="utf-8").splitlines()]
    return [tuple(t.strip() for t in z.rsplit(";;", 1)) for z in zeilen if ";;" in z and not z.startswith("#")]


async def messen(fragen, stellen, vektoren, embedding, reranker) -> None:
    print("\nPlatz der richtigen Stelle (Reranker / Embedding), beste Bewertung:")
    gut, zaehlt = 0, 0
    for frage, ziel in fragen:
        beste, nach_e = await suchen(frage, stellen, vektoren, embedding, reranker)
        wert = beste[0][1]
        if ziel == "-":
            print(f"   –  /  –   {wert:.3f}  {frage}" + (f"   ✗ {stellen[beste[0][0]].datei}" if wert >= 0.3 else ""))
            continue
        if ziel == "?":
            s = stellen[beste[0][0]]
            print(f"   ?  /  {nach_e.index(beste[0][0]) + 1:<2}  {wert:.3f}  {frage}   → {s.datei}")
            continue
        zaehlt += 1
        r = next((n for n, (i, _) in enumerate(beste, 1) if ziel.lower() in stellen[i].datei.lower()), None)
        e = next((n for n, i in enumerate(nach_e, 1) if ziel.lower() in stellen[i].datei.lower()), None)
        gut += r is not None and r <= BESTE
        print(f"  {r or '–':>3} / {e or '–':>3}   {wert:.3f}  {frage}" + ("" if e else f"   (nichts mit „{ziel}“)"))
    if zaehlt:
        print(f"\n{gut} von {zaehlt} Fragen: richtige Stelle unter den besten {BESTE}")
    print("\n– heißt: gehört nicht ins Buch, der Wert sollte niedrig sein; ✗ ab 0,3. ? heißt: beste Fundstelle, bitte selbst beurteilen.")


async def mitlesen(fragen: list[str], stellen, vektoren, embedding, reranker, grenzen=(0.02, 0.05, 0.1, 0.3, 0.5)) -> None:
    """Bei welchen Fragen eines Katalogs hätte sich ein Buch gemeldet?"""
    treffer, beginn = [], time.monotonic()
    for n, frage in enumerate(fragen, 1):
        beste, _ = await suchen(frage, stellen, vektoren, embedding, reranker)
        treffer.append((beste[0][1], frage, stellen[beste[0][0]].datei))
        if n % 200 == 0:
            print(f"  {n} von {len(fragen)} …", flush=True)
    treffer.sort(reverse=True)
    print(f"\n{len(fragen)} Fragen, je {(time.monotonic() - beginn) / len(fragen):.2f} s")
    for g in grenzen:
        n = sum(w >= g for w, _, _ in treffer)
        print(f"  ab {g:<4}: {n:>4} Fragen ({100 * n / len(fragen):.1f} %)")
    print("\nDie 40 höchsten:")
    for w, frage, wo in treffer[:40]:
        print(f"  {w:.3f}  {frage[:90]}   → {wo[-90:]}")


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
    try:
        stellen = buch_laden(a.ordner, Zerleger(tokenizer_laden(k.wiki.tokenizer), 250, 0.0))
    except (ValueError, KeyError, TypeError, zipfile.BadZipFile) as e:
        print(f"✗ Buch nicht lesbar: {e}")
        return 1
    if not stellen:
        print("✗ Kein EPUB und keine Markdown- oder Textdateien mit Inhalt gefunden.")
        return 1
    try:
        async with Embedding(k.embedding) as emb, Reranker(k.reranker) as rer, Sprachmodell(k.sprachmodell) as modell:
            beginn = time.monotonic()
            vektoren = await einbetten(emb, [f"{s.titel}: {s.text}" for s in stellen])
            print(f"{len({s.datei for s in stellen})} Kapitel und Unterkapitel, {len(stellen)} Abschnitte, eingebettet in {time.monotonic() - beginn:.1f} s")
            if a.fragen and a.fragen.suffix == ".md":
                from kassandra.pruefstand.fragen import lies
                await mitlesen(list(dict.fromkeys(f.text for f in lies(a.fragen))), stellen, vektoren, emb, rer)
                return 0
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
