"""Zugang zum LanguageTool-Server (eigener Dienst, HTTP-Schnittstelle /v2/check)."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..config import GrammatikConfig
from .verbindung import DienstFehler, Verbindung


@dataclass
class Treffer:
    regel: str
    start: int
    laenge: int
    text: str                                 # die beanstandete Stelle
    vorschlaege: list[str] = field(default_factory=list)
    meldung: str = ""
    kategorie: str = ""


class LanguageTool:
    def __init__(self, config: GrammatikConfig):
        self.config = config
        self.verbindung = Verbindung("LanguageTool", config.adresse, config.zeitlimit)

    async def schliessen(self):
        await self.verbindung.schliessen()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.schliessen()

    async def pruefen(self, text: str) -> list[Treffer]:
        roh = await self.verbindung.post_formular("/v2/check", {"text": text, "language": self.config.sprache})
        if not isinstance(roh, dict) or not isinstance(roh.get("matches"), list):
            raise DienstFehler("LanguageTool", f"unerwartete Antwort: {str(roh)[:200]}")
        treffer = []
        for m in roh["matches"]:
            try:
                start, laenge = int(m["offset"]), int(m["length"])
                treffer.append(Treffer(regel=str(m["rule"]["id"]), start=start, laenge=laenge,
                                       text=text[start:start + laenge],
                                       vorschlaege=[str(r["value"]) for r in m.get("replacements") or []][:5],
                                       meldung=str(m.get("message", "")),
                                       kategorie=str(((m["rule"].get("category") or {}).get("id")) or "")))
            except (KeyError, TypeError, ValueError):
                continue
        return treffer

    async def version(self) -> str:
        roh = await self.verbindung.post_formular("/v2/check", {"text": "Test.", "language": self.config.sprache})
        return str((roh.get("software") or {}).get("version", "?")) if isinstance(roh, dict) else "?"


class _Aus:
    """Platzhalter, wenn [grammatik] modus = aus: verhält sich wie ein geschlossener Zugang."""
    async def __aenter__(self):
        return None

    async def __aexit__(self, *_):
        pass


def oeffnen(config: GrammatikConfig):
    """async with languagetool.oeffnen(k.grammatik) as lt: … – lt ist None, wenn die Prüfung aus ist."""
    return _Aus() if config.modus == "aus" else LanguageTool(config)
