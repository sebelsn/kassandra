"""Das Formular, das durch die Schrittkette wandert.

Jede Stufe liest und schreibt nur ihre Felder. Was eine Stufe liest und schreibt, steht unten bei
der jeweiligen Klasse. Am Ende wird das ganze Formular als eine JSON-Datei gespeichert
(protokoll/mitschnitt.py), damit sich jede Antwort Schritt für Schritt nachvollziehen lässt.

Neue Felder kommen mit der Stufe dazu, die sie braucht.
"""

from __future__ import annotations

import dataclasses
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class Gespraechsstand:
    """Was vom letzten Turn dieses Gesprächs bekannt ist. Kommt aus dem Memory (memory/gespraechsstand.py)."""
    thema: str = ""
    begriffe: list[str] = field(default_factory=list)
    letzte_tools: list[str] = field(default_factory=list)
    letzter_wert: str = ""
    letzte_antwort: str = ""        # Kern der letzten Antwort, z. B. „Am Anfang ging es um den 15. März 2027.“


@dataclass
class Turn:
    """Ein früherer Turn desselben Gesprächs. Kommt aus dem Memory (memory/gespraechsstand.py)."""
    zeit: datetime
    frage: str
    antwort: str                    # was Kassandra gesagt hat – keine geprüfte Quelle
    thema: str = ""
    typ: str = ""
    begriffe: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    letzter_wert: str = ""


@dataclass
class Analyse:
    """Ergebnis der Analyse-Stufe (pipeline/analyse.py). Liest: frage, zeit, gespraechsstand, vorherige_fragen."""
    thema: str = ""
    absicht: str = ""
    begriffe: list[str] = field(default_factory=list)
    gegeben: str = ""
    gesucht: str = ""
    typ: str = ""
    tools: list[str] = field(default_factory=list)
    unklar: str = ""
    gegenstaende: list[str] = field(default_factory=list)   # worüber man nachschlagen würde; zwei bei Vergleichen
    wort: str = ""                  # nach dessen Bedeutung, Herkunft, Schreibung … gefragt wird (Wörterbuch)


@dataclass
class WerkzeugErgebnis:
    """Ein Werkzeugaufruf und sein Ergebnis (pipeline/werkzeugstufe.py)."""
    name: str
    argumente: dict = field(default_factory=dict)
    text: str = ""                  # so bekommt die Antwortstufe das Ergebnis zu sehen
    wert: float | None = None       # numerisches Hauptergebnis, falls es eins gibt
    einheit: str = ""
    formel: str = ""                # Rechenweg, nur fürs Protokoll
    fehler: str = ""
    warnungen: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.fehler


@dataclass
class Nachschlag:
    """Nachschlagen im Lexikon (/kiwix!, pipeline/nachschlagen.py). Liest: frage, analyse."""
    quelle: str = ""                # "kiwix"
    modus: str = "explizit"         # explizit (/kiwix!) | hintergrund | nachfrage (bewertung: nur bei Nachfrage)
    suchbegriffe: list[str] = field(default_factory=list)
    gegenstaende: list[str] = field(default_factory=list)  # ab zwei (Vergleich): je Gegenstand ein eigener Artikel
    frage: str = ""                 # wogegen der Reranker bewertet (Anschlussfrage: mit dem Thema davor)
    kandidaten: list[dict] = field(default_factory=list)   # titel, weg (titel|suche|begriffsklaerung), gegenstand,
                                                           # runde1, runde2, wert (Mittel beider Runden)
    artikel: list[dict] = field(default_factory=list)      # gewählte Artikel: titel, url, gegenstand, abschnitte
                                                           # (nr, bewertung), abschnitte_gesamt
    text: str = ""                  # was die Antwortstufe als Auszug bekommt
    hinweis: str = ""               # warum es keinen (vollständigen) Auszug gibt
    zeiten_ms: dict = field(default_factory=dict)          # je Teilschritt

    @property
    def titel(self) -> str:
        """Die gewählten Artikel, z. B. „Mars (Planet)“ und „Venus (Planet)“; leer = nichts gefunden."""
        return " und ".join(f"„{a['titel']}“" for a in self.artikel)


@dataclass
class Eingriff:
    """Code hat ein Zwischenergebnis verändert (Router-Regel, Prüfung, Korrektur). Wird mitgezählt."""
    regel: str            # Name der Regel, z. B. "analyse.unbekannte_tools"
    vorher: str = ""
    nachher: str = ""


@dataclass
class Schritt:
    """Protokoll einer Stufe: wie lange, wie viele Tokens, was schiefging."""
    stufe: str
    dauer_ms: float = 0.0
    tokens_prompt: int = 0
    tokens_antwort: int = 0
    fenster: int = 0                 # größter einzelner Modellaufruf, gelesen und geschrieben; Tokens oben sind Summen
    tokens_pro_s: float | None = None
    denken_zeichen: int = 0
    fehler: str = ""


@dataclass
class Zustand:
    # --- Eingang (vor der ersten Stufe gesetzt) ---
    frage: str
    gespraech: str = ""                        # Gesprächs-ID (Conv-ID der Mail)
    zeit: datetime = field(default_factory=datetime.now)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    # --- Kontext (Kontext sammeln) ---
    gespraechsstand: Gespraechsstand = field(default_factory=Gespraechsstand)
    vorherige_fragen: list[str] = field(default_factory=list)
    letzte_turns: list[Turn] = field(default_factory=list)     # älteste zuerst
    kurzfassung: str = ""                      # Turns, die aus dem Fenster fielen (memory/kurzfassung.py)
    fakten: list[str] = field(default_factory=list)            # über den Nutzer, passend zur Frage (memory/fakten.py)
    erinnerungen: list[dict] = field(default_factory=list)     # aus anderen Gesprächen (memory/langzeit.py)
    erinnerung_kandidaten: list[dict] = field(default_factory=list)  # die 5 ähnlichsten, mit Werten (nur Protokoll)
    erinnerung_suche: str = ""                 # wonach der Reranker bewertet hat (Thema und Begriffe)
    erinnerung_themen: list[dict] = field(default_factory=list)  # die 3 ähnlichsten Themen, auch unter der Schwelle
    themen_neu: list[dict] = field(default_factory=list)         # nach diesem Turn neu zusammengefasste Themen
    heimatort: str = ""                        # Wohnort aus den Fakten; leer = [werkzeuge] heimatort

    # --- Befehl (befehle.py): /merke! usw. werden ohne Modell beantwortet ---
    befehl: str = ""
    nachschlagen: str = ""                     # /kiwix! irgendwo in der Mail: "kiwix" (aus der Frage entfernt)
    woerterbuch_befehl: bool = False           # /dict! irgendwo in der Mail (aus der Frage entfernt)

    # --- Stufen ---
    analyse: Analyse | None = None
    werkzeuge: list[WerkzeugErgebnis] = field(default_factory=list)
    nachschlag: Nachschlag | None = None
    woerterbuch: dict | None = None            # Wiktionary-Eintrag (pipeline/woerterbuch.py)
    situation: str = ""                        # stiller Hintergrund: Wetter und Termine (pipeline/lage.py)
    kontext: str = ""                          # was die Antwortstufe als Material und Regeln bekam
    antwort: str = ""
    denken: str = ""                           # Denkprozess der Antwortstufe, nur fürs Protokoll
    grammatik: list[dict] = field(default_factory=list)        # Befunde von LanguageTool (pipeline/grammatik.py)
    fakten_vorschlag: list[str] = field(default_factory=list)  # was automatisch gemerkt würde (fakten_auto.py)
    gemerkt: list[str] = field(default_factory=list)           # was automatisch gemerkt wurde ([fakten] auto = an)

    # --- Protokoll (alle Stufen) ---
    schritte: list[Schritt] = field(default_factory=list)
    eingriffe: list[Eingriff] = field(default_factory=list)
    regeln: list[str] = field(default_factory=list)            # mitgeschickte Regeln der Antwortstufe

    def eingriff(self, regel: str, vorher="", nachher=""):
        self.eingriffe.append(Eingriff(regel, str(vorher), str(nachher)))

    @property
    def fehler(self) -> list[str]:
        return [f"{s.stufe}: {s.fehler}" for s in self.schritte if s.fehler]

    def als_dict(self) -> dict:
        def umwandeln(wert):
            if isinstance(wert, datetime):
                return wert.isoformat(timespec="seconds")
            return wert
        d = dataclasses.asdict(self)
        d["zeit"] = umwandeln(self.zeit)
        for t in d["letzte_turns"]:
            t["zeit"] = umwandeln(t["zeit"])
        return d

    def speichern(self, pfad: Path):
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(json.dumps(self.als_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
