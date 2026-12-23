"""Die Schrittkette: in welcher Reihenfolge die Stufen laufen. Nur die Reihenfolge – Fehlerbehandlung,
Zeitmessung und Details liegen in den Stufen selbst. Dienst (dienst.py) und Prüfstand (lauf_befehl.py) nutzen
beide diese eine Kette.
"""

from __future__ import annotations

import asyncio
import logging

from . import befehle, regeln, werkzeuge
from .config import Config
from .memory import fakten, fakten_auto, gespraechsstand, langzeit
from .memory.datenbank import Datenbank
from .modell.sprachmodell import Sprachmodell
from .pipeline import analyse, antwort, grammatik, lage, nachschlagen, werkzeugstufe, woerterbuch
from .zustand import Zustand

log = logging.getLogger("kassandra")


async def _situation(z: Zustand, umfeld: asyncio.Task | None) -> None:
    """Nur bei Gesprächen und Abwägungen ohne Werkzeug; sonst liefert das Werkzeug, was gebraucht wird."""
    if umfeld is None:
        return
    a = z.analyse
    if a is None or a.tools or a.typ not in lage.OHNE_WERKZEUG or z.nachschlagen or z.woerterbuch_befehl:
        umfeld.cancel()
        return
    try:
        z.situation = await asyncio.wait_for(umfeld, 3)
    except asyncio.TimeoutError:
        pass
    except Exception:                       # Beiwerk darf keine Antwort verhindern
        log.exception("Stiller Hintergrund fehlgeschlagen")


async def beantworten(z: Zustand, modell: Sprachmodell, config: Config, db: Datenbank | None = None,
                      reranker=None, bis: str = "antwort", languagetool=None, embedding=None,
                      lexikon=None) -> Zustand:
    """bis="analyse": nur bis zur Analyse (Prüfstand). db=None: ohne Gedächtnis. languagetool=None: ohne Grammatik.
    embedding=None: ohne Langzeitsuche. lexikon=None: /kiwix! findet nichts (wiki.oeffnen)."""
    if await befehle.erledigt(z, db, config):           # /merke! usw. ohne Modell
        return z
    if db is not None:
        gespraechsstand.laden(z, db, config.memory)
        await fakten.laden(z, db, config, reranker)
    suche = (asyncio.create_task(langzeit.vorauswaehlen(z, db, embedding, config, reranker))   # parallel zur Analyse
             if db is not None and bis != "analyse" else None)
    umfeld = (asyncio.create_task(lage.situation(config, z.zeit, z.heimatort))                  # ebenfalls parallel
              if bis != "analyse" and regeln.aktiv(config, "situation") else None)
    await analyse.ausfuehren(z, modell, config, werkzeuge.namen(config))
    await _situation(z, umfeld)
    if suche is not None:
        await langzeit.bewerten(z, await suche, reranker, config)            # braucht Thema und Begriffe
    if bis == "analyse":
        if db is not None:       # damit Ketten auch im reinen Analyse-Lauf ihren Gesprächsstand haben
            gespraechsstand.speichern(z, db, ohne_antwort=True)
        return z
    werkzeug = werkzeugstufe.ausfuehren(z, modell, config) if z.analyse is not None else asyncio.sleep(0)
    await asyncio.gather(werkzeug, nachschlagen.ausfuehren(z, lexikon, embedding, reranker, config),   # unabhängig
                         woerterbuch.ausfuehren(z, lexikon, config))
    await antwort.ausfuehren(z, modell, config)         # auch ohne Analyse: dann eben ohne Material
    await grammatik.ausfuehren(z, languagetool, config)
    if db is not None:
        gespraechsstand.speichern(z, db)
        await langzeit.speichern(z, db, embedding, config, modell)
        await fakten_auto.pruefen(z, db, modell, config)
    return z
