"""Nachschlagen: den passenden Artikel finden und daraus die Abschnitte, die die Frage beantworten.

Ablauf:
  1. Kandidaten: je Suchbegriff der Artikel mit genau diesem Titel (Weiterleitungen aufgelöst) und die Treffer
     der Volltextsuche der ZIM-Datei. Ist der Titel eine Begriffsklärung („Mars“), kommen die dort verlinkten
     Artikel dazu, mit ihrer Zeile als Kurztext („Mars (Planet), der vierte Planet …“).
  2. Runde 1: der Reranker bewertet „Titel: Kurztext“ gegen die Frage. Ein Titel allein reicht bei mehrdeutigen
     Begriffen nicht („Raubtier“ gegen die Band „Raubtier“).
  3. Runde 2: die besten drei mit ihrer ganzen Zusammenfassung erneut. Entscheidend ist der Mittelwert beider
     Runden. (# Regel: wiki.zwei_runden)
     Begriffsklärungsseiten kommen nach hinten.
     Liegt der beste unter [wiki] min_bewertung, gibt es keinen Auszug (ehrlich „nichts gefunden“ statt eines
     fremden Artikels).
  4. Abschnitte: der Artikel in Stücke, die genau ins Embedding passen (abschnitte.py). Vorauswahl über das dichte
     Embedding aller Abschnitte, dann ColBERT für die besten, dann der Reranker. Die Suchfrage dafür ist
     „Titel: Frage“: der Titel legt fest, welche Wortbedeutung gemeint ist.
Besonderheiten:
  - Die Einleitung (erster Absatz) steht immer am Anfang des Auszugs, dazu die besten Abschnitte in der Reihenfolge
    des Artikels. (# Regel: wiki.einleitung_zuerst)
  - Begriffsklärungen werden aufgelöst. (# Regel: wiki.begriffsklaerung)
  - Zwei Gegenstände (Vergleich, Verbindung; Feld „gegenstaende“ der Analyse): jeder bekommt seine eigene
    Rangfolge – Kandidaten nur aus seinem Begriff (der Artikel mit genau dem Titel samt Begriffsklärung; nur ohne
    ihn die Volltextsuche), bewertet gegen „Gegenstand: Frage“ – und gibt Einleitung und
    zwei Abschnitte in den Auszug. Gegen die ganze Frage verlor ein Artikel, der nur eine Hälfte abdeckt, gegen
    ähnlich klingende Fremde (Kondensator (Verfahrenstechnik) vor Akkumulator, Thomaskirche (Hemer) vor Leipzig).
  - Vorfilter (vorfilter.py): bei langen Artikeln gehen nur die [wiki] vorfilter besten Abschnitte nach Stichwörtern
    ins Embedding.
  - Passen alle übrigen Abschnitte in die Vorauswahl ([wiki] vorauswahl ≥ vorfilter), entfallen Embedding und ColBERT:
    Ein schneller Reranker bewertet sie gleich selbst.
  - Hineinlesen ([wiki] artikel_lesen > 1): Statt nach der Einleitung zu wählen, bewertet der Reranker mehrere Artikel ganz.
    Die Einleitung zu Uranus nennt keine Monde, der Abschnitt darin schon.
  - Die Frage, gegen die bewertet wird, bringt der Aufrufer mit (bei Anschlussfragen mit dem Thema davor).
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass

import numpy as np

from ..config import WikiConfig
from ..modell.verbindung import DienstFehler
from ..zustand import Nachschlag
from . import vorfilter
from .zim import Artikel

SCHNIPSEL = 300             # so viel der Zusammenfassung sieht der Reranker in Runde 1
RUNDE2 = 3                  # so viele Artikel kommen in Runde 2
STAPEL = 16                 # so viele Abschnitte je Anfrage an das Embedding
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


async def artikel_waehlen(frage: str, liste: list[Kandidat], zim, reranker, wk: WikiConfig, n: Nachschlag,
                          uhr, gegenstand: str = "") -> Artikel | None:
    """Der beste Artikel nach seiner Einleitung, oder None unter min_bewertung."""
    folge, wert = await einleitungen_bewerten(frage, liste, zim, reranker, n, uhr, gegenstand)
    if not folge:
        return None
    if wert < wk.min_bewertung:
        vor = f"{gegenstand}: " if gegenstand else ""
        n.hinweis = (f"{n.hinweis}; " if n.hinweis else "") + (
            f"{vor}bester Artikel „{folge[0].titel}“ nur {wert:.3f} (Schwelle {wk.min_bewertung:g})")
        return None
    return folge[0]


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


async def hineinlesen(frage: str, artikel: list[Artikel], anzahl: int, zerleger, reranker, wk: WikiConfig,
                      hoechstens: int, uhr) -> tuple[list[tuple[Artikel, str, list[dict], int]], float]:
    """Alle Abschnitte mehrerer Artikel gegen die Frage bewerten. Der Artikel mit dem besten Abschnitt gewinnt. Unter den besten
    `anzahl` Abschnitten dürfen welche aus weiteren Artikeln sein (zusammen höchstens `hoechstens`), wenn sie gut genug sind.
    Rückgabe: je Artikel Auszug, Abschnitte mit Werten und ihre Gesamtzahl, dazu der beste Wert.
    # Regel: wiki.hineinlesen"""
    alle: list[tuple[int, int, str]] = []                    # (Artikel, Nummer, Text)
    gesamt = []
    for a, art in enumerate(artikel):
        stuecke = zerleger.zerlegen(art.text) or [art.zusammenfassung]
        gesamt.append(len(stuecke))
        nummern = list(range(len(stuecke)))
        if 0 < wk.vorfilter < len(stuecke):
            with uhr("vorfilter"):
                raenge = vorfilter.raenge(vorfilter.bewerten(f"{art.titel}: {frage}", stuecke))
            nummern = sorted(nummern, key=lambda i: raenge[i])[:wk.vorfilter]
        alle += [(a, i, stuecke[i]) for i in nummern]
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


def _kosinus(q: np.ndarray, m: np.ndarray) -> np.ndarray:
    q = q / (np.linalg.norm(q) or 1.0)
    m = m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
    return m @ q


def maxsim(q: np.ndarray, d: np.ndarray) -> float:
    """ColBERT: für jedes Token der Frage das ähnlichste Token des Abschnitts, gemittelt."""
    if q.size == 0 or d.size == 0:
        return 0.0
    return float((q @ d.T).max(axis=1).mean())


_SATZ_TRENNER = re.compile(r"((?<=[.!?])\s+(?=\S))")


def ohne_doppelte(teile: list[str], min_zeichen: int = 25) -> str:
    """Fügt Abschnitte zusammen und lässt Sätze weg, die schon vorkamen (Überlappung benachbarter Abschnitte)."""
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


async def _nach_embedding(suchfrage: str, stuecke: list[str], auswahl: list[int], werte: dict[int, dict], embedding,
                          wk: WikiConfig, colbert: bool, n: Nachschlag, uhr) -> list[int]:
    """Abschnitte nach dem dichten Embedding sortiert, die besten davon nach ColBERT."""
    with uhr("embedding"):
        vektoren = await embedding.dicht([suchfrage])
        for start in range(0, len(auswahl), STAPEL):
            vektoren += await embedding.dicht([stuecke[i] for i in auswahl[start:start + STAPEL]])
    dicht = _kosinus(np.asarray(vektoren[0], dtype=np.float32), np.asarray(vektoren[1:], dtype=np.float32))
    for i, w in zip(auswahl, dicht):
        werte[i]["dicht"] = round(float(w), 3)
    reihe = [auswahl[int(j)] for j in np.argsort(-dicht)]

    if colbert and wk.colbert_kandidaten > 0:
        auswahl = reihe[:wk.colbert_kandidaten]
        try:
            with uhr("colbert"):
                matrizen = await embedding.colbert([suchfrage] + [stuecke[i] for i in auswahl])
            for i, m in zip(auswahl, matrizen[1:]):
                werte[i]["colbert"] = round(maxsim(matrizen[0], m), 3)
            reihe = sorted(auswahl, key=lambda i: -werte[i]["colbert"])
        except DienstFehler as e:            # ohne ColBERT weiter mit der dichten Reihenfolge
            n.hinweis = f"ColBERT nicht verfügbar ({e.meldung}), Vorauswahl nur über das dichte Embedding"
    return reihe


async def abschnitte_waehlen(frage: str, artikel: Artikel, anzahl: int, zerleger, embedding, reranker,
                             wk: WikiConfig, colbert: bool, n: Nachschlag, uhr) -> tuple[str, list[dict], int]:
    """(Auszug, gewählte Abschnitte mit Werten, Zahl aller Abschnitte). anzahl 0: nur die Einleitung, ohne Embedding."""
    einleitung = artikel.zusammenfassung
    if anzahl <= 0:
        return einleitung, [], 0
    stuecke = zerleger.zerlegen(artikel.text)
    if not stuecke:
        return einleitung, [], 0
    if len(stuecke) <= anzahl:
        return ohne_doppelte([einleitung] + stuecke), [{"nr": i} for i in range(len(stuecke))], len(stuecke)
    suchfrage = f"{artikel.titel}: {frage}"
    werte: dict[int, dict] = {i: {"nr": i} for i in range(len(stuecke))}

    # Stichwort-Rang immer protokollieren (billig): so zeigt auch ein Lauf ohne Vorfilter, was er verloren hätte.
    with uhr("vorfilter"):
        for i, r in enumerate(vorfilter.raenge(vorfilter.bewerten(suchfrage, stuecke))):
            werte[i]["stichwort_rang"] = r
    auswahl = list(range(len(stuecke)))
    if 0 < wk.vorfilter < len(stuecke):
        auswahl = sorted(auswahl, key=lambda i: werte[i]["stichwort_rang"])[:wk.vorfilter]

    platz = max(wk.vorauswahl, anzahl)
    reihe = auswahl
    if len(auswahl) > platz:                     # sonst bewertet der Reranker ohnehin alle
        reihe = await _nach_embedding(suchfrage, stuecke, auswahl, werte, embedding, wk, colbert, n, uhr)

    vorauswahl = reihe[:platz]
    with uhr("reranker_abschnitte"):
        bewertungen = await reranker.bewerten(suchfrage, [stuecke[i] for i in vorauswahl])
    for i, b in zip(vorauswahl, bewertungen):
        werte[i]["bewertung"] = round(b, 3)
    beste = sorted(vorauswahl, key=lambda i: -werte[i]["bewertung"])[:anzahl]
    text = ohne_doppelte([einleitung] + [stuecke[i] for i in sorted(beste)])   # in der Reihenfolge des Artikels
    return text, [werte[i] for i in beste], len(stuecke)


async def nachschlagen(frage: str, suchbegriffe: list[str], zim, zerleger, embedding, reranker,
                       wk: WikiConfig, colbert: bool = True, gegenstaende: list[str] | None = None) -> Nachschlag:
    gegenstaende = list(dict.fromkeys(g for g in (gegenstaende or []) if g.strip()))[:wk.gegenstaende_max]
    vergleich = len(gegenstaende) >= 2
    n = Nachschlag(quelle="kiwix", suchbegriffe=suchbegriffe, frage=frage,
                   gegenstaende=gegenstaende if vergleich else [])
    uhr = _Uhr(n.zeiten_ms)
    lesen = wk.artikel_lesen if wk.abschnitte > 0 else 1
    anzahl = wk.abschnitte

    # (Gegenstand, Suchbegriffe, Frage für den Reranker)
    gruppen = ([(g, [g], f"{g}: {frage}") for g in gegenstaende] if vergleich else [("", suchbegriffe, frage)])
    gewaehlt: list[tuple[str, str, Artikel]] = []
    if lesen > 1 and vergleich:                      # je Gegenstand ein Artikel, die Abschnitte gerecht geteilt
        anzahl = max(1, -(-(wk.abschnitte + 1) // len(gruppen)))
    teile = []
    for gegenstand, begriffe, bewertet in gruppen:
        with uhr("suche"):
            liste = await kandidaten(zim, begriffe, wk.treffer_je_suche, titel_reicht=vergleich)
        if not liste:
            vor = f"{gegenstand}: " if gegenstand else ""
            n.hinweis = (f"{n.hinweis}; " if n.hinweis else "") + f"{vor}kein Artikel zu den Suchbegriffen"
            continue
        if lesen > 1:
            for versuch in (1, 2) if vergleich else (1,):
                if versuch == 2:                     # Regel: wiki.liste_statt_artikel
                    with uhr("suche"):
                        liste = await kandidaten(zim, begriffe, wk.treffer_je_suche, verweise_immer=True)
                folge, _ = await einleitungen_bewerten(bewertet, liste, zim, reranker, n, uhr, gegenstand, lesen)
                folge = [a for a in folge if not a.begriffsklaerung] or folge
                if not folge:
                    continue
                treffer, wert = await hineinlesen(bewertet, folge, anzahl, zerleger, reranker, wk,
                                                  1 if vergleich else wk.artikel_max, uhr)
                if wert >= wk.min_bewertung * VIELE_CHANCEN:
                    for artikel, text, abschnitte, gesamt in treffer:
                        if all(artikel.titel != a["titel"] for a in n.artikel):
                            n.artikel.append({"titel": artikel.titel, "url": artikel.url, "gegenstand": gegenstand,
                                              "abschnitte": abschnitte, "abschnitte_gesamt": gesamt})
                            teile.append((artikel.titel, text))
                    break
            else:
                vor = f"{gegenstand}: " if gegenstand else ""
                n.hinweis = (f"{n.hinweis}; " if n.hinweis else "") + f"{vor}kein Artikel mit passendem Abschnitt"
            continue
        artikel = await artikel_waehlen(bewertet, liste, zim, reranker, wk, n, uhr, gegenstand)
        if artikel is None and vergleich:
            # Regel: wiki.liste_statt_artikel
            with uhr("suche"):
                liste = await kandidaten(zim, begriffe, wk.treffer_je_suche, verweise_immer=True)
            artikel = await artikel_waehlen(bewertet, liste, zim, reranker, wk, n, uhr, gegenstand)
        if artikel is not None and all(artikel.pfad != a.pfad for _, _, a in gewaehlt):
            gewaehlt.append((gegenstand, bewertet, artikel))
    if lesen > 1:
        n.text = _zusammen(teile)
        return n
    if not gewaehlt:
        if not n.hinweis:
            n.hinweis = "kein Artikel zu den Suchbegriffen"
        return n

    anzahl = wk.abschnitte if len(gewaehlt) == 1 or wk.abschnitte <= 0 else max(1, wk.abschnitte - 1)
    with uhr("abschnitte"):
        for gegenstand, bewertet, artikel in gewaehlt:
            text, abschnitte, gesamt = await abschnitte_waehlen(bewertet, artikel, anzahl, zerleger, embedding,
                                                                reranker, wk, colbert, n, uhr)
            n.artikel.append({"titel": artikel.titel, "url": artikel.url, "gegenstand": gegenstand,
                              "abschnitte": abschnitte, "abschnitte_gesamt": gesamt})
            teile.append((artikel.titel, text))
    n.text = _zusammen(teile)
    return n


def _zusammen(teile: list[tuple[str, str]]) -> str:
    if len(teile) <= 1:
        return teile[0][1] if teile else ""
    return "\n\n".join(f"Aus „{t}“:\n{x}" for t, x in teile)
