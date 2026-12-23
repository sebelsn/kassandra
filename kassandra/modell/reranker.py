"""Zugang zum Reranker (bge-reranker-v2-m3 auf der iGPU): bewertet, wie gut Texte zu einer Frage passen."""

from __future__ import annotations

from ..config import Reranker as RerankerConfig
from .verbindung import DienstFehler, Verbindung

PFAD = "/v1/score"


class Reranker:
    def __init__(self, config: RerankerConfig):
        self.config = config
        self.verbindung = Verbindung("Reranker", config.adresse, config.zeitlimit)

    async def schliessen(self):
        await self.verbindung.schliessen()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.schliessen()

    async def bewerten(self, frage: str, texte: list[str]) -> list[float]:
        """Eine Bewertung pro Text, in derselben Reihenfolge wie die Texte. Höher = passender."""
        if not texte:
            return []
        roh = await self.verbindung.post(PFAD, {"model": self.config.modell, "text_1": frage, "text_2": texte})
        return _bewertungen(roh, len(texte))

    async def sortieren(self, frage: str, texte: list[str]) -> list[tuple[float, int]]:
        """(Bewertung, Index) absteigend sortiert."""
        werte = await self.bewerten(frage, texte)
        return sorted(((w, i) for i, w in enumerate(werte)), reverse=True)


def _bewertungen(roh, anzahl: int) -> list[float]:
    # Form wie vLLM /v1/score: {"data": [{"index": 0, "score": 0.93}, ...]}
    # Rückfall wie /v1/rerank:  {"results": [{"index": 0, "relevance_score": 0.93}, ...]}
    if isinstance(roh, dict) and isinstance(roh.get("data"), list):
        eintraege, feld = roh["data"], "score"
    elif isinstance(roh, dict) and isinstance(roh.get("results"), list):
        eintraege, feld = roh["results"], "relevance_score"
    else:
        raise DienstFehler("Reranker", f"unerwartete Antwort: {str(roh)[:200]}")
    if len(eintraege) != anzahl:
        raise DienstFehler("Reranker", f"{anzahl} Texte geschickt, aber {len(eintraege)} Bewertungen erhalten")
    werte = [0.0] * anzahl
    for e in eintraege:
        try:
            werte[int(e["index"])] = float(e[feld])
        except (KeyError, ValueError, TypeError, IndexError):
            raise DienstFehler("Reranker", f"Bewertung nicht lesbar: {e!r}"[:200]) from None
    return werte
