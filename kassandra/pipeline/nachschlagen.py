"""Nachschlagen in der Wikipedia (ZIM-Datei). Ohne Sprachmodell. Zwei Modi:

  explizit (/kiwix!)  ein Auszug als Hauptquelle: Einleitung und die drei besten Abschnitte
  Hintergrund         ohne Befehl, bei faktenfrage, beschreibung und bewertung, wenn die Analyse kein Werkzeug
                      angefordert hat (sonst verdrängt ein allgemeiner Absatz die konkrete Zahl des Werkzeugs).
                      Nur die Einleitung, bei beschreibung zwei Abschnitte; strengere
                      Schwelle. Im Kontext als ergänzender Hintergrund (Regel wiki_hintergrund), bei bewertung nur
                      „bei Nachfrage“. Findet er nichts, steht nichts im Kontext.

Liest:     zustand.nachschlagen (von befehle.py gesetzt), .frage, .analyse (Thema, Begriffe, Typ, Tools)
Schreibt:  zustand.nachschlag, ein Schritt „nachschlagen“

Suchbegriffe, in dieser Reihenfolge:
  1. Begriffe in Anführungszeichen – der Nutzer hat sie ausdrücklich markiert
  2. die ganze Frage, wenn sie nur ein Stichwort ist („/kiwix! PhysX“)
  3. Gegenstände, Thema und Begriffe aus der Analyse
  4. notfalls der Anfang der Frage
Bewertet wird gegen die Frage; kommt keiner der Begriffe der Analyse darin vor (Anschlussfrage „Wie tief kann er
tauchen?“), mit dem Thema davor: „Pottwal: Wie tief kann er tauchen?“. Sonst weiß der Reranker nicht, wer „er“ ist.
# Regel: wiki.thema_vor_der_frage
"""

from __future__ import annotations

import dataclasses
import re
import time

from ..config import Config
from ..wiki import rangfolge
from ..zustand import Nachschlag, Schritt, Zustand

_ZITAT = re.compile(r'"([^"\n]{2,80})"|„([^“”\n]{2,80})[“”]|(?<!\w)\'([^\'\n]{2,80})\'(?!\w)')
_FUELLWOERTER = {
    "ich", "du", "er", "sie", "es", "wir", "ihr", "mir", "mich", "dir", "dich", "uns", "was", "wer", "wie", "wo",
    "wann", "warum", "wieso", "weshalb", "welche", "welcher", "welches", "bitte", "danke", "hallo", "ist", "sind",
    "bedeutet", "ein", "eine", "einen", "der", "die", "das", "den", "dem", "und", "oder", "über", "zu", "zum", "zur",
    "von", "vom", "mit", "für", "bei", "nach", "in", "im", "an", "am", "auf", "gibt", "kannst", "kann", "erzähl",
    "erzähle", "nenne", "erkläre", "mehr", "etwas"}


def suchbegriffe(z: Zustand) -> list[str]:
    frage = z.frage.strip()
    zitate = [" ".join(next(g for g in m.groups() if g).split()) for m in _ZITAT.finditer(frage)]
    if zitate:
        return list(dict.fromkeys(zitate))
    kurz = frage.strip(" \t\r\n.!?,;:")
    woerter = kurz.split()
    if kurz and "\n" not in kurz and len(woerter) <= 3 and not any(w.lower() in _FUELLWOERTER for w in woerter):
        return [kurz]
    a = z.analyse
    begriffe = (a.gegenstaende[:2] + [a.thema] + a.begriffe[:4]) if a is not None else []
    aus: dict[str, str] = {}
    for b in begriffe:
        b = " ".join((b or "").split())
        if len(b) >= 2 and b.lower() not in aus:
            aus[b.lower()] = b
    if aus:
        return list(aus.values())
    erster = re.split(r"[.!?\n]", frage, maxsplit=1)[0].strip()[:80]
    return [erster] if erster else []


MAX_FRAGE = 400          # Zeichen; der Reranker liest die Frage zu jedem Abschnitt noch einmal mit


def bewertungsfrage(z: Zustand) -> str:
    a = z.analyse
    frage = z.frage
    if len(frage) > MAX_FRAGE:                   # lange Mail: was die Analyse als gesucht nennt
        gesucht = " ".join(a.gesucht.split()) if a is not None else ""
        frage = gesucht if len(gesucht) >= 10 else frage[:MAX_FRAGE].rsplit(None, 1)[0]
    if a is None or not a.thema.strip():
        return frage
    klein = frage.lower()
    gegenstand = next((g.split(" (")[0].strip() for g in a.gegenstaende if g.strip()), "")
    if z.letzte_turns and gegenstand and not any(g.split(" (")[0].strip().lower() in klein for g in a.gegenstaende if g.strip()):
        return f"{gegenstand}: {frage}"          # „Wie tief kann er tauchen?“: „tauchen“ steht da, der Pottwal nicht
    if any(b.strip() and b.strip().lower() in klein for b in [a.thema] + a.begriffe + a.gegenstaende):
        return frage
    return f"{a.thema.strip()}: {frage}"


HINTERGRUND_TYPEN = ("faktenfrage", "beschreibung", "bewertung")


def hintergrund_modus(z: Zustand, config: Config) -> str:
    """"hintergrund", "nachfrage" oder "" (kein Hintergrund)."""
    a = z.analyse
    if (z.nachschlagen or not config.wiki.hintergrund or a is None or a.typ not in HINTERGRUND_TYPEN or a.tools
            or not (a.thema.strip() or a.begriffe or a.gegenstaende)):
        return ""
    return "nachfrage" if a.typ == "bewertung" else "hintergrund"


async def ausfuehren(z: Zustand, lexikon, embedding, reranker, config: Config) -> None:
    modus = "explizit" if z.nachschlagen else hintergrund_modus(z, config)
    if not modus or (modus != "explizit" and lexikon is None):
        return
    wk = config.wiki
    if modus != "explizit":
        wk = dataclasses.replace(wk, min_bewertung=wk.hintergrund_min_bewertung, vorfilter=wk.hintergrund_vorfilter,
                                 artikel_lesen=wk.hintergrund_artikel_lesen,
                                 abschnitte={"beschreibung": wk.hintergrund_abschnitte,
                                             "faktenfrage": wk.hintergrund_abschnitte_fakten}.get(z.analyse.typ, 0))
    schritt = Schritt("nachschlagen")
    z.schritte.append(schritt)
    beginn = time.monotonic()
    begriffe = suchbegriffe(z)
    try:
        if lexikon is None or embedding is None or reranker is None:
            z.nachschlag = Nachschlag(quelle=z.nachschlagen, suchbegriffe=begriffe,
                                      hinweis="Nachschlagewerk nicht eingerichtet")
        elif not begriffe:
            z.nachschlag = Nachschlag(quelle=z.nachschlagen or "kiwix", hinweis="keine Suchbegriffe")
        else:
            z.nachschlag = await rangfolge.nachschlagen(bewertungsfrage(z), begriffe, lexikon.zim, lexikon.zerleger, embedding,
                                                        reranker, wk, colbert=config.embedding.colbert,
                                                        gegenstaende=z.analyse.gegenstaende if z.analyse else None)
    except Exception as e:          # Dienst oder ZIM-Datei: die Antwort kommt trotzdem, nur ohne Auszug
        meldung = getattr(e, "meldung", None) or f"{type(e).__name__}: {e}"
        schritt.fehler = meldung
        z.nachschlag = Nachschlag(quelle=z.nachschlagen, suchbegriffe=begriffe,
                                  hinweis=f"Nachschlagen fehlgeschlagen: {meldung}")
    finally:
        schritt.dauer_ms = (time.monotonic() - beginn) * 1000
        if z.nachschlag is not None:
            z.nachschlag.modus = modus
