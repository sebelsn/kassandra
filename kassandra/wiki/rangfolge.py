"""Nachschlagen: den passenden Artikel finden und daraus die Abschnitte, die die Frage beantworten.

Ablauf:
  1. Kandidaten: je Suchbegriff der Artikel mit genau diesem Titel (Weiterleitungen aufgelöst) und die Treffer
     der Volltextsuche der ZIM-Datei. Ist der Titel eine Begriffsklärung („Mars“), kommen die dort verlinkten
     Artikel dazu, mit ihrer Zeile als Kurztext („Mars (Planet), der vierte Planet …“). (# Regel: wiki.begriffsklaerung)
  2. Einleitungen: Der Reranker bewertet erst „Titel: Kurztext“ gegen die Frage, dann bei den besten die ganze
     Zusammenfassung; der Mittelwert zählt. (# Regel: wiki.zwei_runden) Begriffsklärungsseiten kommen nach hinten.
  3. Hineinlesen: Die besten [wiki] artikel_lesen Artikel bewertet der Reranker Abschnitt für Abschnitt. Es gewinnt der Artikel mit dem
     besten Abschnitt: Die Einleitung zu Uranus nennt keine Monde, der Abschnitt darin schon.
     Sollen keine Abschnitte in den Auszug (Hintergrund „nur bei Nachfrage“), entscheidet die Einleitung allein.
  4. Liegt der beste Wert unter der Schwelle, gibt es keinen Auszug (ehrlich „nichts gefunden“ statt eines fremden Artikels).
Besonderheiten:
  - Die Einleitung steht immer am Anfang des Auszugs, dazu die besten Abschnitte in der Reihenfolge des Artikels.
    (# Regel: wiki.einleitung_zuerst)
  - Mehrere Gegenstände (Vergleich, Verbindung; Feld „gegenstaende“ der Analyse): jeder bekommt seine eigene
    Rangfolge – Kandidaten nur aus seinem Begriff, bewertet gegen „Gegenstand: Frage“ – und genau einen Artikel. Gegen die
    ganze Frage verlor ein Artikel, der nur eine Hälfte abdeckt, gegen ähnlich klingende Fremde (Thomaskirche (Hemer) vor Leipzig).
  - Die Frage, gegen die bewertet wird, bringt der Aufrufer mit (bei Anschlussfragen mit dem Thema davor).
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass

from ..config import WikiConfig
from ..zustand import Nachschlag
from .zim import Artikel

SCHNIPSEL = 300             # so viel der Zusammenfassung sieht der Reranker in Runde 1
RUNDE2 = 3                  # so viele Artikel kommen in Runde 2
MIN_WEITERER = 0.5          # ab dieser Bewertung darf ein Abschnitt aus einem weiteren Artikel mit
VIELE_CHANCEN = 5           # beim Hineinlesen gilt min_bewertung mal diesem Faktor: der beste von hundert Abschnitten liegt
                            # auch in einem unpassenden Artikel höher als eine einzelne Einleitung


class _Uhr:
    def __init__(self, zeiten: dict):
        self.zeiten = zeiten

    def __call__(self, name: str):
        uhr = self

        class _Messung:
            def __enter__(self):
                self.beginn = time.monotonic()

            def __exit__(self, *_):
                uhr.zeiten[name] = round(uhr.zeiten.get(name, 0) + (time.monotonic() - self.beginn) * 1000)
        return _Messung()


@dataclass
class Kandidat:
    artikel: Artikel
    weg: str                # titel | suche | begriffsklaerung
    schnipsel: str = ""     # Kurztext für Runde 1; leer = Anfang der Zusammenfassung


async def kandidaten(zim, suchbegriffe: list[str], je_suche: int, titel_reicht: bool = False,
                     verweise_immer: bool = False) -> list[Kandidat]:
    """Jeder Artikel nur einmal. Titel- und Suchtreffer kommen mit Text, Ziele einer Begriffsklärung erst nur mit
    ihrer Zeile (geladen wird später nur, wer in Runde 2 kommt).
    titel_reicht: gibt es einen Artikel mit genau diesem Titel (oder eine Begriffsklärung), keine Volltextsuche –
    für Gegenstände, die die Analyse schon als Lexikon-Stichwort nennt. Sonst gewinnt bei „Mars oder Venus?“
    leicht ein Überblicksartikel, der beide erwähnt, für beide Seiten.
    verweise_immer: die Links des Titelartikels auch dann als Kandidaten, wenn er nicht als Begriffsklärung erkannt
    wurde (Listen wie „Thomaskirche ist der Name von Kirchen, die …“)."""
    gefunden: dict[str, Kandidat] = {}

    async def dazu(a: Artikel, weg: str, schnipsel: str = "", laden: bool = True):
        if a.pfad in gefunden:
            return
        if laden:
            a = await asyncio.to_thread(zim.laden, a)
            if not a.text.strip():
                return
        gefunden[a.pfad] = Kandidat(a, weg, schnipsel)

    for b in suchbegriffe:
        a = await asyncio.to_thread(zim.titel, b)
        if a is None:
            continue
        await dazu(a, "titel")
        k = gefunden.get(a.pfad)
        if k is not None and (k.artikel.begriffsklaerung or verweise_immer):
            for ziel, zeile in await asyncio.to_thread(zim.verweise, k.artikel):
                await dazu(ziel, "begriffsklaerung", zeile, laden=False)
    if titel_reicht and gefunden:
        return list(gefunden.values())
    for b in suchbegriffe:
        for a in await asyncio.to_thread(zim.suchen, b, je_suche):
            await dazu(a, "suche")
    return list(gefunden.values())


async def einleitungen_bewerten(frage: str, liste: list[Kandidat], zim, reranker, n: Nachschlag, uhr, gegenstand: str = "",
                                anzahl: int = RUNDE2) -> tuple[list[Artikel], float]:
    """Runde 1 und 2: die besten Artikel nach ihrer Einleitung und der Wert des ersten. Schreibt n.kandidaten."""
    texte = [f"{k.artikel.titel}: {k.schnipsel or k.artikel.zusammenfassung[:SCHNIPSEL]}" for k in liste]
    with uhr("runde1"):
        r1 = await reranker.bewerten(frage, texte)
    eintraege = [{"titel": k.artikel.titel, "weg": k.weg, "runde1": round(w, 3)} for k, w in zip(liste, r1)]
    if gegenstand:
        for e in eintraege:
            e["gegenstand"] = gegenstand
    folge = sorted(range(len(liste)), key=lambda i: -r1[i])[:anzahl]
    for i in folge:                                  # Ziele einer Begriffsklärung erst jetzt laden
        if not liste[i].artikel.text:
            liste[i].artikel = await asyncio.to_thread(zim.laden, liste[i].artikel)
    folge = [i for i in folge if liste[i].artikel.text.strip()]
    if len(folge) > 1:
        with uhr("runde2"):
            r2 = await reranker.bewerten(frage, [liste[i].artikel.zusammenfassung for i in folge])
        for i, w in zip(folge, r2):
            eintraege[i]["runde2"] = round(w, 3)
            eintraege[i]["wert"] = round((r1[i] + w) / 2, 3)
        folge = sorted(folge, key=lambda i: -eintraege[i]["wert"])
        echte = [i for i in folge if not liste[i].artikel.begriffsklaerung]
        folge = echte + [i for i in folge if i not in echte]
    n.kandidaten += sorted(eintraege, key=lambda e: (-e.get("wert", -1), -e["runde1"]))
    if not folge:
        return [], 0.0
    return [liste[i].artikel for i in folge], eintraege[folge[0]].get("wert", eintraege[folge[0]]["runde1"])


async def hineinlesen(frage: str, artikel: list[Artikel], anzahl: int, zerleger, reranker, hoechstens: int,
                      uhr) -> tuple[list[tuple[Artikel, str, list[dict], int]], float]:
    """Alle Abschnitte mehrerer Artikel gegen die Frage bewerten. Der Artikel mit dem besten Abschnitt gewinnt. Unter den besten
    `anzahl` Abschnitten dürfen welche aus weiteren Artikeln sein (zusammen höchstens `hoechstens`), wenn sie gut genug sind.
    Rückgabe: je Artikel Auszug, Abschnitte mit Werten und ihre Gesamtzahl, dazu der beste Wert.
    # Regel: wiki.hineinlesen"""
    alle: list[tuple[int, int, str]] = []                    # (Artikel, Nummer, Text)
    gesamt = []
    for a, art in enumerate(artikel):
        stuecke = zerleger.zerlegen(art.text) or [art.zusammenfassung]
        gesamt.append(len(stuecke))
        alle += [(a, i, stueck) for i, stueck in enumerate(stuecke)]
    with uhr("hineinlesen"):
        # Der Titel steht beim Abschnitt, nicht bei der Frage: So werden alle Artikel an derselben Frage gemessen.
        werte = await reranker.bewerten(frage, [f"{artikel[a].titel}: {text}" for a, _, text in alle])
    bester = {a: max(w for w, (b, _, _) in zip(werte, alle) if b == a) for a in {a for a, _, _ in alle}}
    folge = sorted(bester, key=lambda a: (-round(bester[a], 2), a))     # gleichauf: die bessere Einleitung
    erster = folge[0]
    dabei = {erster}
    gewaehlt: list[int] = []
    for k in sorted(range(len(alle)), key=lambda k: -werte[k]):
        a = alle[k][0]
        if len(gewaehlt) == anzahl:
            break
        if a not in dabei:
            if len(dabei) >= hoechstens or werte[k] < MIN_WEITERER:
                continue
            dabei.add(a)
        gewaehlt.append(k)
    aus = []
    for a in folge:
        meine = sorted(k for k in gewaehlt if alle[k][0] == a)
        if a == erster or meine:
            text = ohne_doppelte([artikel[a].zusammenfassung] + [alle[k][2] for k in meine])
            aus.append((artikel[a], text, [{"nr": alle[k][1], "bewertung": round(werte[k], 3)}
                                           for k in sorted(meine, key=lambda k: -werte[k])], gesamt[a]))
    return aus, bester[erster]


_SATZ_TRENNER = re.compile(r"((?<=[.!?])\s+(?=\S))")


def ohne_doppelte(teile: list[str], min_zeichen: int = 25) -> str:
    """Fügt Abschnitte zusammen und lässt Sätze weg, die schon vorkamen (der erste Abschnitt enthält die Einleitung)."""
    gesehen: set[str] = set()
    aus = []
    for teil in teile:
        absaetze = []
        for absatz in re.split(r"\n{2,}", teil):
            stuecke = _SATZ_TRENNER.split(absatz.strip())
            behalten = ""
            for i in range(0, len(stuecke), 2):
                satz = stuecke[i]
                schluessel = " ".join(satz.split())
                if len(schluessel) >= min_zeichen:
                    if schluessel in gesehen:
                        continue
                    gesehen.add(schluessel)
                behalten += (stuecke[i - 1] if behalten and i else "") + satz
            if behalten.strip():
                absaetze.append(behalten.strip())
        if absaetze:
            aus.append("\n\n".join(absaetze))
    return "\n\n".join(aus)


async def _lesen(frage: str, liste: list[Kandidat], anzahl: int, hoechstens: int, gegenstand: str, zim, zerleger, reranker,
                 wk: WikiConfig, n: Nachschlag, uhr) -> tuple[list[tuple[Artikel, str, list[dict], int]], str]:
    """Die passenden Artikel mit ihrem Auszug, oder ein leeres Ergebnis und der Grund."""
    folge, wert = await einleitungen_bewerten(frage, liste, zim, reranker, n, uhr, gegenstand,
                                              wk.artikel_lesen if anzahl > 0 else RUNDE2)
    if not folge:
        return [], "kein Artikel zu den Suchbegriffen"
    if anzahl <= 0:
        if wert < wk.min_bewertung:
            return [], f"bester Artikel „{folge[0].titel}“ nur {wert:.3f} (Schwelle {wk.min_bewertung:g})"
        return [(folge[0], folge[0].zusammenfassung, [], 0)], ""
    folge = [a for a in folge if not a.begriffsklaerung] or folge
    treffer, wert = await hineinlesen(frage, folge, anzahl, zerleger, reranker, hoechstens, uhr)
    schwelle = wk.min_bewertung * VIELE_CHANCEN
    if wert < schwelle:
        return [], f"kein Artikel mit passendem Abschnitt, bester „{treffer[0][0].titel}“ {wert:.3f} (Schwelle {schwelle:g})"
    return treffer, ""


async def nachschlagen(frage: str, suchbegriffe: list[str], zim, zerleger, reranker, wk: WikiConfig,
                       gegenstaende: list[str] | None = None) -> Nachschlag:
    gegenstaende = list(dict.fromkeys(g for g in (gegenstaende or []) if g.strip()))[:wk.gegenstaende_max]
    vergleich = len(gegenstaende) >= 2
    n = Nachschlag(quelle="kiwix", suchbegriffe=suchbegriffe, frage=frage, gegenstaende=gegenstaende if vergleich else [])
    uhr = _Uhr(n.zeiten_ms)
    # (Gegenstand, Suchbegriffe, Frage für den Reranker)
    gruppen = [(g, [g], f"{g}: {frage}") for g in gegenstaende] if vergleich else [("", suchbegriffe, frage)]
    anzahl = wk.abschnitte
    if vergleich and anzahl > 0:                     # je Gegenstand ein Artikel, die Abschnitte gerecht geteilt
        anzahl = max(1, -(-(anzahl + 1) // len(gruppen)))
    teile, hinweise = [], []
    for gegenstand, begriffe, bewertet in gruppen:
        treffer, grund = [], ""
        for mit_verweisen in (False, True) if vergleich else (False,):          # Regel: wiki.liste_statt_artikel
            with uhr("suche"):
                liste = await kandidaten(zim, begriffe, wk.treffer_je_suche, titel_reicht=vergleich and not mit_verweisen,
                                         verweise_immer=mit_verweisen)
            if not liste:
                grund = grund or "kein Artikel zu den Suchbegriffen"
                break
            treffer, grund = await _lesen(bewertet, liste, anzahl, 1 if vergleich else wk.artikel_max, gegenstand, zim, zerleger,
                                          reranker, wk, n, uhr)
            if treffer:
                break
        if grund:
            hinweise.append(f"{gegenstand}: {grund}" if gegenstand else grund)
        for artikel, text, abschnitte, gesamt in treffer:
            if all(artikel.titel != a["titel"] for a in n.artikel):
                n.artikel.append({"titel": artikel.titel, "url": artikel.url, "gegenstand": gegenstand,
                                  "abschnitte": abschnitte, "abschnitte_gesamt": gesamt})
                teile.append((artikel.titel, text))
    n.hinweis = "; ".join(hinweise)
    n.text = _zusammen(teile)
    return n


def _zusammen(teile: list[tuple[str, str]]) -> str:
    if len(teile) <= 1:
        return teile[0][1] if teile else ""
    return "\n\n".join(f"Aus „{t}“:\n{x}" for t, x in teile)
