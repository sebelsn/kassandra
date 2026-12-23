"""Zugang zum Embedding-Dienst (BGE-M3 auf der NPU): dichte Vektoren und ColBERT-Vektoren.

Dicht:   ein Vektor pro Text            – für Memory und Vorauswahl
ColBERT: ein Vektor pro Token eines Textes – für die genaue Rangfolge weniger Kandidaten (MaxSim)
"""

from __future__ import annotations

import base64

import numpy as np

from ..config import Embedding as EmbeddingConfig
from .verbindung import DienstFehler, Verbindung

PFAD_DICHT = "/v1/embeddings"
PFAD_COLBERT = "/v1/embeddings/colbert"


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

    async def colbert(self, texte: list[str]) -> list[np.ndarray]:
        """Eine Matrix (Tokens × Dimension) pro Text, pro Token normiert."""
        if not self.config.colbert:
            raise DienstFehler("Embedding", "ColBERT ist in der Konfiguration ausgeschaltet ([embedding] colbert)")
        if not texte:
            return []
        roh = await self.verbindung.post(PFAD_COLBERT, {"model": self.config.modell, "input": texte})
        return [_matrix(e) for e in _eintraege(roh, len(texte), "Embedding (ColBERT)")]


def _eintraege(roh, anzahl: int, dienst: str) -> list[dict]:
    if not isinstance(roh, dict) or not isinstance(roh.get("data"), list):
        raise DienstFehler(dienst, f"unerwartete Antwort ohne 'data': {str(roh)[:200]}")
    daten = sorted(roh["data"], key=lambda e: e.get("index", 0))
    if len(daten) != anzahl:
        raise DienstFehler(dienst, f"{anzahl} Texte geschickt, aber {len(daten)} Ergebnisse erhalten")
    return daten


def _matrix(eintrag: dict) -> np.ndarray:
    """Der Server liefert {"shape": [n, d], "data": base64, "dtype": "float16"|"float32"}."""
    try:
        typ = np.float16 if eintrag.get("dtype", "float16") == "float16" else np.float32
        roh = base64.b64decode(eintrag["data"])
        return np.frombuffer(roh, dtype=typ).reshape(eintrag["shape"]).astype(np.float32)
    except (KeyError, ValueError, TypeError) as e:
        raise DienstFehler("Embedding (ColBERT)", f"Matrix nicht lesbar: {type(e).__name__}: {e}") from None
