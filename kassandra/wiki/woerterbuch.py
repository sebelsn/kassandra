"""Wörterbuch: der deutsche Teil eines Wiktionary-Eintrags (ZIM-Datei), aufgeräumt und auf das Wesentliche gekürzt.

Aufbau des Textes, wie zim.Zim.laden() ihn liefert:
    Siehe auch: …                       (Verweis auf die andere Schreibweise, z. B. „bank“)
    Bank (Deutsch)                      Sprachüberschrift; weitere Sprachen folgen als „Bank (Englisch)“ usw.
    Substantiv, f, Bänke                Wortart – je Wortart ein Block (Bank als Möbel, Bank als Geldinstitut)
    Worttrennung:  Aussprache:  Bedeutungen:  Herkunft:  Synonyme:  …  Beispiele:  Redewendungen:  Wortbildungen:
    Übersetzungen                       (ohne Doppelpunkt; die Tabellen sind schon weg, übrig bleiben Wiederholungen)
    Referenzen und weiterführende Informationen:  Quellen:
Behalten wird nur der deutsche Teil, ohne Aussprache, Übersetzungen, Referenzen und Quellen; lange Listen und
Belegzitate werden gekürzt. Flexionsformen („ging“: „… Präteritum Aktiv des Verbs gehen“) bringen den Eintrag der
Grundform mit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_ZEICHEN = 3500
MAX_ZEILEN_JE_ABSCHNITT = {"Beispiele": 2, "Unterbegriffe": 2, "Wortbildungen": 2, "Charakteristische Wortkombinationen": 2,
                          "Redewendungen": 4}
MAX_ZEILE = 220

WEG = ("Aussprache", "Übersetzungen", "Referenzen", "Quellen", "Ähnliche Wörter", "Das Gesuchte nicht gefunden",
       "Siehe auch", "Anmerkung", "Hörbeispiele", "Reime")
_SPRACHE = re.compile(r"^(?P<wort>[^:,]+?) \((?P<sprache>[A-ZÄÖÜ][a-zäöüß]+(?:[ -][A-ZÄÖÜ]?[a-zäöüß]+)*)\)$")
_GRUNDFORM = re.compile(r"\bdes (?:Verbs|Substantivs|Adjektivs|Pronomens|Artikels|Numerales) „?([^\s„“]+?)“?\s*$", re.M)


def _abschnitt(zeile: str) -> str | None:
    """Name eines Abschnitts („Bedeutungen“), wenn die Zeile eine Abschnittsüberschrift ist."""
    z = zeile.strip()
    if z == "Übersetzungen":
        return z
    if z.endswith(":") and len(z) <= 80 and z[:1].isupper() and not z.startswith("["):
        return z[:-1].strip()
    return None


@dataclass
class Eintrag:
    wort: str                   # wie gesucht
    titel: str                  # wie im Wiktionary
    url: str
    text: str                   # aufgeräumter deutscher Teil
    hat_bedeutungen: bool
    grundform: str = ""         # bei Flexionsformen
    abschnitte: list[str] = field(default_factory=list)


def deutscher_teil(text: str) -> str:
    """Die Zeilen zwischen „… (Deutsch)“ und der nächsten Sprachüberschrift. Leer, wenn es keinen deutschen Teil gibt."""
    zeilen = text.split("\n")
    aus, drin = [], False
    for z in zeilen:
        s = z.strip()
        m = _SPRACHE.match(s)
        if m and not s.endswith(":"):
            if m.group("sprache") == "Deutsch":
                drin = True
                continue
            if drin:
                break
        if drin:
            aus.append(z)
    return "\n".join(aus).strip()


def aufraeumen(teil: str) -> tuple[str, list[str]]:
    """Abschnitte ohne Nutzen weglassen, lange kürzen. (Text, Namen der behaltenen Abschnitte)."""
    bloecke: list[tuple[str | None, list[str]]] = [(None, [])]
    zeilen_alle = [z.strip() for z in teil.split("\n") if z.strip()]
    for i, s in enumerate(zeilen_alle):
        name = _abschnitt(s)
        if name is None and i + 1 < len(zeilen_alle) and zeilen_alle[i + 1] == "Worttrennung:":
            bloecke.append((None, [s]))                     # Wortart eines weiteren Blocks („Substantiv, f, Banken“)
            continue
        if name is not None:
            bloecke.append((name, []))
        else:
            bloecke[-1][1].append(s)
    aus, namen = [], []
    for name, zeilen in bloecke:
        if name is None:
            if aus and zeilen:
                aus.append("")                              # Leerzeile vor jeder weiteren Wortart
            aus += zeilen                                   # Wortart-Zeile
            continue
        if any(name.startswith(w) for w in WEG):
            continue
        if not zeilen:                                       # Wortart-Überschrift eines weiteren Blocks endet mit „:“?
            continue
        grenze = MAX_ZEILEN_JE_ABSCHNITT.get(name)
        if grenze and len(zeilen) > grenze:
            zeilen = zeilen[:grenze] + ["…"]
        zeilen = [z if len(z) <= MAX_ZEILE else z[:MAX_ZEILE].rsplit(" ", 1)[0] + " …" for z in zeilen]
        aus.append(f"{name}: " + (zeilen[0] if len(zeilen) == 1 else "\n  " + "\n  ".join(zeilen)))
        namen.append(name)
    return "\n".join(aus), namen


def _kuerzen(text: str, max_zeichen: int) -> str:
    if len(text) <= max_zeichen:
        return text
    return text[:max_zeichen].rsplit("\n", 1)[0] + "\n…"


def eintrag(zim, wort: str, max_zeichen: int = MAX_ZEICHEN, grundform_folgen: bool = True) -> Eintrag | None:
    """Wiktionary-Eintrag mit deutschem Teil zu genau diesem Wort (Schreibweise so, groß, klein). None: keiner."""
    w = " ".join((wort or "").split())
    if not w:
        return None
    for variante in dict.fromkeys((w, w[:1].upper() + w[1:], w.lower())):
        a = zim.titel(variante)
        if a is None:
            continue
        a = zim.laden(a)
        teil = deutscher_teil(a.text)
        if not teil:
            continue
        text, namen = aufraeumen(teil)
        e = Eintrag(wort=w, titel=a.titel, url=a.url, text=text, hat_bedeutungen="Bedeutungen" in namen,
                    abschnitte=namen)
        m = _GRUNDFORM.search(teil)
        if grundform_folgen and m and not e.hat_bedeutungen and m.group(1).lower() != a.titel.lower():
            g = eintrag(zim, m.group(1), max_zeichen=max_zeichen // 2, grundform_folgen=False)
            if g is not None:
                e.grundform = g.titel
                e.text += f"\n\nGrundform „{g.titel}“:\n{g.text}"
                e.hat_bedeutungen = e.hat_bedeutungen or g.hat_bedeutungen
        e.text = _kuerzen(e.text, max_zeichen)
        return e
    return None

