"""Zugang zum Embedding-Dienst (BGE-M3): ein dichter Vektor pro Text, für das Gedächtnis."""

from __future__ import annotations

from ..config import Embedding as EmbeddingConfig
from .verbindung import DienstFehler, Verbindung

PFAD_DICHT = "/v1/embeddings"


class Embedding:
    def __init__(self, config: EmbeddingConfig):
        self.config = config
        self.verbindung = Verbindung("Embedding", config.adresse, config.zeitlimit)
        self.dimension: int | None = None      # wird beim ersten Aufruf bekannt

    async def schliessen(self):
        await self.verbindung.schliessen()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.schliessen()

    async def dicht(self, texte: list[str]) -> list[list[float]]:
        """Ein Vektor pro Text, in derselben Reihenfolge wie die Texte."""
        if not texte:
            return []
        roh = await self.verbindung.post(PFAD_DICHT, {"model": self.config.modell, "input": texte})
        eintraege = _eintraege(roh, len(texte), "Embedding")
        vektoren = [e.get("embedding") for e in eintraege]
        if any(not isinstance(v, list) or not v for v in vektoren):
            raise DienstFehler("Embedding", "Antwort enthält leere oder ungültige Vektoren")
        self.dimension = len(vektoren[0])
        return vektoren


def _eintraege(roh, anzahl: int, dienst: str) -> list[dict]:
    if not isinstance(roh, dict) or not isinstance(roh.get("data"), list):
        raise DienstFehler(dienst, f"unerwartete Antwort ohne 'data': {str(roh)[:200]}")
    daten = sorted(roh["data"], key=lambda e: e.get("index", 0))
    if len(daten) != anzahl:
        raise DienstFehler(dienst, f"{anzahl} Texte geschickt, aber {len(daten)} Ergebnisse erhalten")
    return daten
