"""Automatisches Merken: welche Sätze einer Mail dauerhafte Tatsachen über den Schreiber sind.

Erst ein Vorfilter ohne Modell (Aussagesätze in der Ich-Form, nichts Sensibles), dann urteilt das Modell je Satz
nur ja/nein. Gespeichert würde der Satz wörtlich – das Modell schreibt nichts um.
[fakten] auto = log: nur in zustand.fakten_vorschlag festhalten (zum Messen); an: auch speichern (zustand.gemerkt).
"""

from __future__ import annotations

import asyncio
import json
import re
import time

from .. import prompts
from ..config import Config
from ..modell.sprachmodell import Sprachmodell
from ..modell.verbindung import DienstFehler
from ..zustand import Schritt, Zustand
from . import fakten
from .datenbank import Datenbank

_ICH = re.compile(r"\b(ich|mein|meine|meinen|meinem|meiner|meines|mir|mich|wir|unser|unsere|unseren|unserem|unserer)\b",
                  re.I)
_SENSIBEL = re.compile(r"krank|diagnos|krebs|diabet|medikament|tablette|therap|depress|schwanger|schulden|gehalt|lohn"
                       r"|iban|passwort|kennwort|\bpin\b|kreditkarte|konto|religi|partei", re.I)
_SAETZE = re.compile(r"(?<=[.!?])\s+|\n+")
MAX_JE_MAIL = 2
MAX_KANDIDATEN = 8
SCHEMA = {"type": "object", "properties": {"fakt": {"type": "string", "enum": ["ja", "nein"]}},
          "required": ["fakt"], "additionalProperties": False}
BEISPIELE = [   # bewusst andere Sätze als in den Tests
    ("Ich wohne in Leipzig.", "ja"), ("Übermorgen fliege ich nach Rom.", "nein"),
    ("Meine Tochter heißt Lea.", "ja"), ("Das Wetter ist heute schön.", "nein"),
    ("Ich arbeite als Tischler.", "ja"), ("Ich habe heute keine Lust zu kochen.", "nein"),
    ("Mein Hund ist drei Jahre alt.", "ja"), ("Ich würde gern wissen, wie spät es in Tokio ist.", "nein"),
    ("Ich fahre einen roten Passat.", "ja"), ("Ich bin gerade erkältet.", "nein"),
]


def kandidaten(text: str) -> list[str]:
    """Sätze, die als Fakt in Frage kommen: Ich-Form, keine Frage, nicht zu kurz oder lang, nichts Sensibles."""
    raus = []
    for s in _SAETZE.split(text or ""):
        s = s.strip()
        if not (8 <= len(s) <= fakten.MAX_ZEICHEN) or s.startswith((">", "/")) or s.endswith("?"):
            continue
        if _ICH.search(s) and not _SENSIBEL.search(s):
            raus.append(s)
        if len(raus) >= MAX_KANDIDATEN:
            break
    return raus


def _nachrichten(satz: str) -> list[dict]:
    n = [{"role": "system", "content": prompts.lade("fakt_urteil")}]
    for s, a in BEISPIELE:
        n += [{"role": "user", "content": s}, {"role": "assistant", "content": json.dumps({"fakt": a})}]
    return n + [{"role": "user", "content": satz}]


async def _urteil(modell: Sprachmodell, satz: str, zeitlimit: float) -> bool:
    a = await modell.chat(_nachrichten(satz), json_schema=SCHEMA, schema_name="fakt", denken=None,
                          max_tokens=20, temperatur=0.0, zeitlimit=zeitlimit)
    return a.json().get("fakt") == "ja"


async def pruefen(z: Zustand, db: Datenbank, modell: Sprachmodell, config: Config) -> None:
    fk = config.fakten
    if fk.auto == "aus" or not (fk.aktiv and config.memory.aktiv) or z.befehl:
        return
    if z.analyse is not None and z.analyse.typ == "abschluss":
        return
    saetze = kandidaten(z.frage)
    if not saetze:
        return
    schritt = Schritt("fakten_auto")
    z.schritte.append(schritt)
    beginn = time.monotonic()
    ergebnisse = await asyncio.gather(*[_urteil(modell, s, config.analyse.zeitlimit) for s in saetze],
                                      return_exceptions=True)
    schritt.dauer_ms = (time.monotonic() - beginn) * 1000
    fehler = [e for e in ergebnisse if isinstance(e, BaseException)]
    if fehler:
        e = fehler[0]
        schritt.fehler = f"{len(fehler)} Urteil(e) fehlgeschlagen: {e.meldung if isinstance(e, DienstFehler) else e}"
    z.fakten_vorschlag = [s for s, r in zip(saetze, ergebnisse) if r is True][:MAX_JE_MAIL]
    if fk.auto != "an":
        return
    for s in z.fakten_vorschlag:
        status, fid, text = fakten.merken(db, s, fk.max, quelle="auto", gespraech=z.gespraech, jetzt=z.zeit)
        if status == "neu":
            z.gemerkt.append(text)
