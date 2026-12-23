"""Nachschlagewerk: die Wikipedia als ZIM-Datei (Kiwix), offline.

  zim.py         ZIM-Datei lesen: Titel, Suche, bereinigter Text
  abschnitte.py  Artikel in Abschnitte zerlegen, die genau ins Embedding der NPU passen
  rangfolge.py   Artikel wählen (Reranker in zwei Runden) und die passenden Abschnitte (Embedding, ColBERT, Reranker)

oeffnen() liefert ein Lexikon oder None (nicht eingerichtet); der Grund steht dann in .grund.
Die Pakete libzim, beautifulsoup4 und tokenizers sind optional: pip install -e '.[kiwix]'
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from ..config import Config

log = logging.getLogger(__name__)


@dataclass
class Lexikon:
    zim: object
    zerleger: object
    woerterbuch: object = None      # Wiktionary (zim.Zim) oder None


class oeffnen:
    """async with wiki.oeffnen(config) as lexikon: … – lexikon ist None, wenn [wiki] nicht eingerichtet ist."""

    def __init__(self, config: Config):
        self.config = config
        self.grund = ""

    def laden(self) -> Lexikon | None:
        wk = self.config.wiki
        if not wk.aktiv or not wk.zim.strip():
            self.grund = "[wiki] ist aus oder zim leer"
            return None
        if not Path(wk.zim).expanduser().is_file():
            self.grund = f"ZIM-Datei {wk.zim} nicht gefunden"
            return None
        try:
            from .abschnitte import Zerleger, tokenizer_laden
            from .zim import Zim
            zim = Zim(str(Path(wk.zim).expanduser()))
            zerleger = Zerleger(tokenizer_laden(wk.tokenizer), wk.abschnitt_tokens, wk.ueberlappung,
                                wk.min_fuellung)
        except ImportError as e:
            self.grund = f"Paket fehlt ({e.name}): pip install -e '.[kiwix]'"
            return None
        except Exception as e:
            self.grund = f"{type(e).__name__}: {e}"
            return None
        woerterbuch = None
        if wk.wiktionary.strip():
            if Path(wk.wiktionary).expanduser().is_file():
                try:
                    woerterbuch = Zim(str(Path(wk.wiktionary).expanduser()))
                except Exception as e:
                    log.warning("Wiktionary nicht lesbar: %s", e)
            else:
                log.warning("Wiktionary-Datei %s nicht gefunden", wk.wiktionary)
        return Lexikon(zim, zerleger, woerterbuch)

    async def __aenter__(self) -> Lexikon | None:
        lexikon = self.laden()
        if lexikon is None and self.config.wiki.aktiv and self.config.wiki.zim.strip():
            log.warning("Nachschlagewerk nicht verfügbar: %s", self.grund)
        return lexikon

    async def __aexit__(self, *_):
        return False
