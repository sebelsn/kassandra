"""Vorfilter vor dem Embedding: Stichwortsuche (BM25) über die Abschnitte eines Artikels, ohne NPU.

Das Embedding aller Abschnitte ist beim Nachschlagen fast die ganze Zeit (0,19 s je Abschnitt
auf der NPU). Der Vorfilter wählt die [wiki] vorfilter besten Abschnitte
nach Stichwörtern; nur sie gehen ins Embedding, dann ColBERT und Reranker.

Gezählt wird über Buchstaben-Trigramme der Wörter, nicht über ganze Wörter: Deutsche Beugung und Komposita
(„tauchen“ – „Tauchtiefe“, „Mond“ – „Monde“) teilen so die meisten Trigramme, ohne Stammformenlexikon.
Füllwörter fallen vorher weg (dieselbe Liste wie die Stichwortsuche im Gedächtnis).
"""

from __future__ import annotations

import math
from collections import Counter

from ..memory.stichworte import suchwoerter


def trigramme(text: str) -> list[str]:
    aus = []
    for w in suchwoerter(text):
        w = f" {w} "
        aus += [w[i:i + 3] for i in range(len(w) - 2)]
    return aus


def bewerten(anfrage: str, abschnitte: list[str], k1: float = 1.2, b: float = 0.75) -> list[float]:
    """BM25 je Abschnitt (höher = mehr passende Stichwörter)."""
    docs = [Counter(trigramme(a)) for a in abschnitte]
    if not docs:
        return []
    n = len(docs)
    mittel = sum(sum(d.values()) for d in docs) / n or 1.0
    df = Counter(t for d in docs for t in d)
    werte = []
    for d in docs:
        laenge = sum(d.values()) or 1
        s = 0.0
        for t in set(trigramme(anfrage)):
            if t not in d:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * d[t] * (k1 + 1) / (d[t] + k1 * (1 - b + b * laenge / mittel))
        werte.append(s)
    return werte


def raenge(werte: list[float]) -> list[int]:
    """Rang je Abschnitt, 1 = bester."""
    reihe = sorted(range(len(werte)), key=lambda i: -werte[i])
    rang = [0] * len(werte)
    for r, i in enumerate(reihe, 1):
        rang[i] = r
    return rang
