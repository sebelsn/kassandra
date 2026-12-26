"""Config: liest kassandra.toml und geheim.toml, setzt Standards ein, prüft die Werte.

Wo die Dateien liegen (der erste Treffer gilt):
  1. ausdrücklich angegeben:   kassandra --config /pfad/kassandra.toml …
  2. Umgebungsvariable:        KASSANDRA_CONFIG=/pfad/kassandra.toml
  3. Standardort:              ~/.config/kassandra/kassandra.toml   (bzw. $XDG_CONFIG_HOME/kassandra/)
geheim.toml liegt immer im selben Ordner wie kassandra.toml.
Daten (Datenbank, Mitschnitte, Protokolle) liegen standardmäßig in ~/.local/share/kassandra/
(bzw. $XDG_DATA_HOME/kassandra/), solange [dienst] datenordner nichts anderes sagt.

Jeder Abschnitt der Datei ist eine Klasse mit Standardwerten. Fehler und Warnungen werden
gesammelt und am Ende gemeinsam gemeldet, damit man nicht für jeden Tippfehler neu starten muss.
"""

from __future__ import annotations

import dataclasses
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .zeit import WOCHENTAGE

STANDARD_DATEI = "kassandra.toml"
GEHEIM_DATEI = "geheim.toml"

# Abschnitte, die später dazukommen. Sie dürfen schon in der Datei stehen und werden bis dahin übergangen.
SPAETERE_ABSCHNITTE = {"tools", "vision"}


class ConfigFehler(Exception):
    """Die Konfiguration ist unbrauchbar. .fehler und .warnungen enthalten die Meldungen."""

    def __init__(self, fehler: list[str], warnungen: list[str] | None = None):
        super().__init__("\n".join(fehler))
        self.fehler = fehler
        self.warnungen = warnungen or []


# --- Abschnitte -----------------------------------------------------------------------------

@dataclass
class Dienst:
    datenordner: str = ""           # leer = Standardort, relativ = zum Ordner von kassandra.toml
    host: str = "localhost"
    port: int = 8000


@dataclass
class Mail:
    adresse: str = ""
    login: str = ""                 # leer = adresse
    passwort: str = field(default="", repr=False)   # nur aus geheim.toml
    imap_server: str = ""
    imap_port: int = 993
    smtp_server: str = ""           # leer = imap_server
    smtp_port: int = 465
    ordner: str = "INBOX"
    erlaubt: list[str] = field(default_factory=list)
    absender_pruefung: str = "protokollieren"
    pruefserver: str = ""           # nur dem Prüfvermerk dieses Servers glauben; leer = dem obersten
    imap_timeout: int = 120
    smtp_timeout: int = 60
    zeitlimit: int = 900


@dataclass
class Sprachmodell:
    adresse: str = ""
    modell: str = ""
    server: str = "llamacpp"
    kontext: int = 8192
    zeitlimit: float = 120.0


@dataclass
class Embedding:
    adresse: str = ""
    modell: str = "bge-m3"
    colbert: bool = True
    sparse: bool = False
    zeitlimit: float = 30.0


@dataclass
class Reranker:
    adresse: str = ""
    modell: str = "bge-reranker-v2-m3"
    zeitlimit: float = 30.0


DENKSTUFEN = ("aus", "low", "medium", "high")
TYPEN = ("frage", "aufgabe", "berechnung", "faktenfrage", "beschreibung", "bewertung", "abschluss")


@dataclass
class Pipeline:
    max_tools: int = 2              # höchstens so viele Tools pro Frage


@dataclass
class AnalyseStufe:
    denken: str = "aus"                 # aus | low | medium | high – die Analyse füllt nur ein Formular
    zeitlimit: float = 120.0
    max_tokens: int = 1024
    wiederholungsstrafe: float = 1.0    # 1.0 = aus


@dataclass
class WerkzeugStufe:
    denken: str = "aus"                 # erst einschalten, wenn Korrekturrunden gehäuft auftreten
    temperatur: float = 0.3
    max_tokens: int = 1200


def _denken_je_typ() -> dict:
    # Planung und Abwägung (frage, aufgabe) denkt mehr; Rechenergebnisse liefert das Werkzeug.
    return {"frage": "medium", "aufgabe": "medium", "berechnung": "aus", "abschluss": "aus"}


@dataclass
class AntwortStufe:
    denken: str = "low"                 # für alle Typen, die nicht in denken_je_typ stehen
    denken_je_typ: dict = field(default_factory=_denken_je_typ)
    zeitlimit: float = 180.0
    max_tokens: int = 2048              # inklusive Denken, falls die Antwortstufe denkt
    temperatur: float = 0.3
    top_p: float | None = None          # None = Standard des Servers
    top_k: int | None = None
    min_p: float | None = None
    fett_entfernen: bool = True         # **fett** in der Antwort zu normalem Text
    abgeschnitten_kuerzen: bool = True  # bei Abbruch am letzten vollständigen Satz enden

    def denken_fuer(self, typ: str) -> str | None:
        """Denkstufe für den Fragetyp; None = nicht denken."""
        stufe = self.denken_je_typ.get(typ, self.denken)
        return None if stufe == "aus" else stufe


@dataclass
class WerkzeugeConfig:
    heimatort: str = "Berlin"          # Standard für Wetter, wenn kein Ort genannt ist
    breite: float = 52.52              # Koordinaten des Heimatorts für Sonnen- und Mondzeiten
    laenge: float = 13.40
    kalender: str = ""                 # Ordner mit den .ics-Dateien (Radicale); leer = kein Kalender
    etf: bool = True                   # Kurse über Yahoo (braucht das Paket yfinance)
    wetter_cache_s: int = 3600         # so lange gilt das aktuelle Wetter als frisch
    etf_frisch_s: int = 1800           # so lange gilt ein Kurs als frisch


@dataclass
class MemoryConfig:
    aktiv: bool = True
    datei: str = "kassandra.db"        # relativ zum Datenordner
    turns: int = 3                     # so viele frühere Turns des Gesprächs sieht Kassandra
    max_minuten: float = 7 * 24 * 60   # ältere Turns gehören nicht mehr zum laufenden Gespräch. Bei Mail ist eine
                                       # Antwort im selben Thread immer eine Fortsetzung, auch nach einer Nacht.
    max_zeichen: int = 4000            # Obergrenze für den Gesprächsverlauf im Kontext
    kurzfassung: bool = True           # Kurzfassung der Turns, die aus dem Fenster fallen (ohne Modellaufruf)
    kurzfassung_zeichen: int = 1500    # Obergrenze für die Kurzfassung im Kontext
    kurzfassung_tage: float = 7        # so lange gehören frühere Turns zum Gespräch (Mail-Threads über Tage)
    langzeit: bool = True              # Erinnerungen aus anderen Gesprächen (Embedding + Reranker)
    langzeit_max: int = 3              # höchstens so viele Erinnerungen im Kontext
    langzeit_kandidaten: int = 10      # so viele ähnlichste Turns bekommt der Reranker
    langzeit_min_aehnlichkeit: float = 0.5   # darunter gilt die Frage als neues Thema: keine Suche beim Reranker
    langzeit_min_bewertung: float = 0.3      # Mindestwert des Rerankers (gegen Thema und Begriffe) je Erinnerung
    langzeit_kante: float = 0.5        # Graph: ab dieser Ähnlichkeit werden zwei Turns verbunden
    langzeit_stichworte: int = 5       # so viele Treffer der Stichwortsuche kommen zusätzlich zum Reranker
    langzeit_halten_tage: float = 30   # Vergessenskurve: Stärke S = halten_tage × (1 + Abrufe)
    langzeit_vergessen: float = 0.02   # darunter gilt ein Turn als vergessen (ohne Abruf nach etwa 4 Monaten)
    langzeit_gewicht_aktualitaet: float = 0.3   # Anteil der Aktualität an der Reihenfolge (Rest: Ähnlichkeit)
    themen: bool = True                # Themen: eng verbundene Turns mit Zusammenfassung vom Modell
    themen_schwelle: float = 0.65      # Kante, ab der ein Turn zum Thema seines Nachbarn kommt
    themen_max_turns: int = 12         # so viele (jüngste) Turns gehen in eine Zusammenfassung


@dataclass
class FaktenConfig:
    aktiv: bool = True                 # /merke!, /fakten!, /vergiss! und Fakten im Kontext
    auto: str = "log"                  # aus | log (nur protokollieren, was gemerkt würde) | an
    max: int = 60                      # höchstens so viele Fakten
    alle_bis: int = 6                  # bis zu so vielen Fakten kommen alle in den Kontext
    auswahl: int = 3                   # darüber: die passendsten (Reranker)


@dataclass
class GrammatikConfig:
    modus: str = "protokollieren"      # aus | protokollieren (nur Befunde im Mitschnitt) | korrigieren
    adresse: str = "http://localhost:8081"   # LanguageTool-Server
    sprache: str = "de-DE"
    regeln: list[str] = field(default_factory=lambda: ["DE_AGREEMENT"])    # nur diese werden korrigiert
    ignorieren: list[str] = field(default_factory=lambda: ["GERMAN_SPELLER_RULE", "EINHEITEN_METRISCH"])
    # Ganze Kategorien von LanguageTool, die nicht gemeldet werden: Stil, Umgangssprache, Wiederholungen,
    # Typografie, Empfehlungen. Dort nur Geschmack und Fehlalarme.
    ignorieren_kategorien: list[str] = field(default_factory=lambda: [
        "STYLE", "COLLOQUIALISMS", "REDUNDANCY", "REPETITIONS", "REPETITIONS_STYLE", "TYPOGRAPHY",
        "EMPFOHLENE_RECHTSCHREIBUNG"])
    zeitlimit: float = 10.0


@dataclass
class WikiConfig:
    aktiv: bool = True                 # /kiwix! – nur, wenn zim und tokenizer da sind
    zim: str = ""                      # Wikipedia als ZIM-Datei, z. B. /ai_data/kiwix/wikipedia_de_all_nopic.zim
    tokenizer: str = ""                # tokenizer.json von BGE-M3 (oder sein Ordner) – zählt wie die NPU
    treffer_je_suche: int = 5          # so viele Treffer der Volltextsuche je Suchbegriff
    min_bewertung: float = 0.005       # darunter gilt der beste Artikel als „nichts gefunden“
    abschnitt_tokens: int = 500        # Länge eines Abschnitts; die NPU rechnet mit 512, davon 2 Sonderzeichen
    ueberlappung: float = 0.2          # Anteil, um den sich benachbarte Abschnitte überlappen
    min_fuellung: float = 0.7          # beim Schneiden an Satzgrenzen bleibt ein Abschnitt mindestens so voll
    vorfilter: int = 20                # so viele Abschnitte (nach Stichwörtern, BM25) gehen ins Embedding; 0 = alle
    colbert_kandidaten: int = 15       # so viele Abschnitte (nach dem dichten Embedding) bewertet ColBERT
    vorauswahl: int = 5                # so viele davon bewertet der Reranker; ab vorfilter ohne Embedding und ColBERT
    abschnitte: int = 3                # so viele kommen in den Kontext
    # Hintergrund (impliziter Modus, ohne /kiwix!): bei Fakten-, Beschreibungs- und Bewertungsfragen ohne Werkzeug
    hintergrund: bool = True
    hintergrund_min_bewertung: float = 0.06    # strenger als /kiwix!: ein falscher Artikel schadet mehr als ein fehlender
    hintergrund_abschnitte: int = 2            # nur bei typ beschreibung; sonst nur die Einleitung (ohne Embedding)
    hintergrund_vorfilter: int = 10
    hintergrund_abschnitte_fakten: int = 0     # dasselbe bei typ faktenfrage; 0 = nur die Einleitung
    # Hineinlesen statt nach der Einleitung wählen: so viele Kandidaten bewertet der Reranker ganz (1 = aus)
    artikel_lesen: int = 1
    hintergrund_artikel_lesen: int = 1
    artikel_max: int = 1               # aus so vielen Artikeln dürfen Abschnitte kommen, wenn sie gut genug sind
    gegenstaende_max: int = 2          # so viele Gegenstände bekommen bei Vergleichen je einen eigenen Artikel
    # Wörterbuch (Wiktionary als ZIM-Datei): /dict! und ohne Befehl, wenn die Analyse ein Wort nennt („wort“)
    wiktionary: str = ""                       # z. B. /ai_data/kiwix/wiktionary_de_all_nopic.zim; leer = aus
    woerterbuch_hintergrund: bool = True


@dataclass
class WochenmailConfig:
    aktiv: bool = False                # Kassandra schreibt von sich aus, wenn in der nächsten Woche etwas ansteht
    tag: str = "Sonntag"
    uhrzeit: str = "17:00"
    an: str = ""                       # leer = erste Adresse aus [mail] erlaubt


@dataclass
class RegelnConfig:
    aus: list[str] = field(default_factory=list)   # abgeschaltete Sonderregeln, Namen aus regeln.toml


@dataclass
class ProtokollConfig:
    mitschnitt: bool = True            # je Mail das ganze Formular als JSON im Datenordner (mitschnitte/)
    aufbewahren_tage: int = 90         # ältere Mitschnitte löschen; 0 = nie


@dataclass
class Config:
    dienst: Dienst = field(default_factory=Dienst)
    mail: Mail = field(default_factory=Mail)
    sprachmodell: Sprachmodell = field(default_factory=Sprachmodell)
    embedding: Embedding = field(default_factory=Embedding)
    reranker: Reranker = field(default_factory=Reranker)
    pipeline: Pipeline = field(default_factory=Pipeline)
    analyse: AnalyseStufe = field(default_factory=AnalyseStufe)
    werkzeugstufe: WerkzeugStufe = field(default_factory=WerkzeugStufe)
    werkzeuge: WerkzeugeConfig = field(default_factory=WerkzeugeConfig)
    antwort: AntwortStufe = field(default_factory=AntwortStufe)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    fakten: FaktenConfig = field(default_factory=FaktenConfig)
    protokoll: ProtokollConfig = field(default_factory=ProtokollConfig)
    grammatik: GrammatikConfig = field(default_factory=GrammatikConfig)
    wiki: WikiConfig = field(default_factory=WikiConfig)
    regeln: RegelnConfig = field(default_factory=RegelnConfig)
    wochenmail: WochenmailConfig = field(default_factory=WochenmailConfig)
    datei: Path | None = None
    warnungen: list[str] = field(default_factory=list)

    @property
    def datenordner(self) -> Path:
        if not self.dienst.datenordner.strip():
            return standard_datenordner()
        p = Path(self.dienst.datenordner).expanduser()
        if not p.is_absolute() and self.datei is not None:
            p = self.datei.parent / p
        return p

    @property
    def memory_datei(self) -> Path:
        p = Path(self.memory.datei).expanduser()
        return p if p.is_absolute() else self.datenordner / p


# --- Laden ----------------------------------------------------------------------------------

def _xdg(variable: str, standard: str) -> Path:
    wert = os.environ.get(variable, "").strip()
    return Path(wert).expanduser() if wert else Path.home() / standard


def standard_configordner() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / "kassandra"


def standard_datenordner() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share") / "kassandra"


def finde_datei(angegeben: str | os.PathLike | None = None) -> Path:
    """Reihenfolge: ausdrücklich angegeben, Umgebungsvariable KASSANDRA_CONFIG, Standardort."""
    if angegeben:
        return Path(angegeben).expanduser()
    if os.environ.get("KASSANDRA_CONFIG", "").strip():
        return Path(os.environ["KASSANDRA_CONFIG"]).expanduser()
    return standard_configordner() / STANDARD_DATEI


def _lies_toml(pfad: Path, fehler: list[str]) -> dict:
    try:
        with open(pfad, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        fehler.append(f"Datei {pfad} nicht gefunden. Vorlage: kassandra.beispiel.toml im Projektordner.")
    except tomllib.TOMLDecodeError as e:
        fehler.append(f"{pfad.name} ist kein gültiges TOML: {e}")
    except OSError as e:
        fehler.append(f"{pfad} kann nicht gelesen werden: {e.strerror}")
    return {}


def _typname(t) -> str:
    return {"str": "Text", "int": "ganze Zahl", "float": "Zahl", "bool": "true oder false",
            "list[str]": "Liste von Texten"}.get(str(t), str(t))


def _passt(wert, typ: str) -> bool:
    if typ == "str":
        return isinstance(wert, str)
    if typ == "bool":
        return isinstance(wert, bool)
    if typ == "int":
        return isinstance(wert, int) and not isinstance(wert, bool)
    if typ in ("float", "float | None"):
        return isinstance(wert, (int, float)) and not isinstance(wert, bool)
    if typ == "int | None":
        return isinstance(wert, int) and not isinstance(wert, bool)
    if typ == "list[str]":
        return isinstance(wert, list) and all(isinstance(x, str) for x in wert)
    if typ == "dict":
        return isinstance(wert, dict) and all(isinstance(x, str) for x in wert.values())
    return True


# Einstellungen, die es nicht mehr gibt – mit Hinweis, was an ihre Stelle trat.
VERALTET = {
    ("pipeline", "denken_in"): "ersetzt durch „denken“ in [analyse], [werkzeugstufe] und [antwort]",
    ("pipeline", "denkstufe"): "ersetzt durch [antwort] denken und denken_je_typ",
}


_UNGUELTIG: set[str] = set()   # Felder mit falschem Typ – für sie keine zweite Meldung „fehlt“


def _fuelle(klasse, werte: dict, abschnitt: str, fehler: list[str], warnungen: list[str]):
    felder = {f.name: f for f in dataclasses.fields(klasse)}
    obj = klasse()
    for schluessel, wert in werte.items():
        if (abschnitt, schluessel) in VERALTET:
            warnungen.append(f"[{abschnitt}] {schluessel} gibt es nicht mehr: {VERALTET[(abschnitt, schluessel)]}.")
            continue
        if schluessel not in felder:
            vorschlag = _aehnlich(schluessel, felder)
            hinweis = f" Meintest du „{vorschlag}“?" if vorschlag else ""
            warnungen.append(f"[{abschnitt}] {schluessel}: unbekannte Einstellung, wird ignoriert.{hinweis}")
            continue
        typ = str(felder[schluessel].type)
        if not _passt(wert, typ):
            fehler.append(f"[{abschnitt}] {schluessel}: erwartet {_typname(typ)}, gefunden {wert!r}.")
            _UNGUELTIG.add(f"[{abschnitt}] {schluessel}")
            continue
        if typ in ("float", "float | None"):
            wert = float(wert)
        if typ == "dict":            # ergänzt die Standardtabelle, statt sie zu ersetzen
            wert = {**getattr(obj, schluessel), **wert}
        setattr(obj, schluessel, wert)
    return obj


def _aehnlich(wort: str, kandidaten) -> str | None:
    import difflib
    treffer = difflib.get_close_matches(wort, list(kandidaten), n=1, cutoff=0.7)
    return treffer[0] if treffer else None


def lade(datei: str | os.PathLike | None = None, mail_pruefen: bool = True) -> Config:
    """Lädt und prüft die Konfiguration. Wirft ConfigFehler, wenn sie unbrauchbar ist.

    mail_pruefen=False: Mail-Angaben dürfen fehlen (zum Testen nur der Modelle).
    """
    pfad = finde_datei(datei)
    fehler: list[str] = []
    warnungen: list[str] = []
    _UNGUELTIG.clear()

    daten = _lies_toml(pfad, fehler)
    if fehler:
        raise ConfigFehler(fehler)

    geheim_pfad = pfad.parent / GEHEIM_DATEI
    geheim = _lies_toml(geheim_pfad, fehler) if geheim_pfad.exists() else {}
    if fehler:
        raise ConfigFehler(fehler)

    klassen = {"dienst": Dienst, "mail": Mail, "sprachmodell": Sprachmodell,
               "embedding": Embedding, "reranker": Reranker, "pipeline": Pipeline, "analyse": AnalyseStufe,
               "werkzeugstufe": WerkzeugStufe,
               "werkzeuge": WerkzeugeConfig, "antwort": AntwortStufe, "memory": MemoryConfig,
               "fakten": FaktenConfig, "protokoll": ProtokollConfig, "grammatik": GrammatikConfig,
               "wiki": WikiConfig, "regeln": RegelnConfig,
               "wochenmail": WochenmailConfig}
    k = Config(datei=pfad.resolve())
    for name, wert in daten.items():
        if name in klassen:
            if not isinstance(wert, dict):
                fehler.append(f"{name} muss ein Abschnitt sein: [{name}]")
                continue
            if name == "mail" and "passwort" in wert:
                fehler.append("[mail] passwort gehört nicht in kassandra.toml, sondern in geheim.toml.")
                wert = {s: v for s, v in wert.items() if s != "passwort"}
            setattr(k, name, _fuelle(klassen[name], wert, name, fehler, warnungen))
        elif name in SPAETERE_ABSCHNITTE:
            pass
        else:
            vorschlag = _aehnlich(name, list(klassen) + sorted(SPAETERE_ABSCHNITTE))
            hinweis = f" Meintest du [{vorschlag}]?" if vorschlag else ""
            warnungen.append(f"[{name}]: unbekannter Abschnitt, wird ignoriert.{hinweis}")

    passwort = (geheim.get("mail") or {}).get("passwort", "")
    if not isinstance(passwort, str):
        fehler.append("geheim.toml: [mail] passwort muss ein Text sein.")
    else:
        k.mail.passwort = passwort

    _pruefe(k, fehler, warnungen, geheim_pfad, mail_pruefen)
    k.warnungen = warnungen
    if fehler:
        raise ConfigFehler(fehler, warnungen)
    return k


# --- Inhaltliche Prüfung --------------------------------------------------------------------

def adresse_pruefen(adresse: str) -> str | None:
    """Gibt eine Fehlermeldung zurück oder None, wenn die Adresse brauchbar aussieht."""
    if adresse.startswith("unix://"):
        pfad = adresse[len("unix://"):]
        if not pfad.startswith("/"):
            return f"„{adresse}“: nach unix:// muss ein absoluter Pfad folgen, z. B. unix:///run/dienst.sock"
        return None
    if adresse.startswith(("http://", "https://")):
        rest = adresse.split("://", 1)[1]
        if not rest or rest.startswith("/"):
            return f"„{adresse}“: nach http:// fehlt der Rechnername, z. B. http://localhost:8080"
        return None
    return f"„{adresse}“: muss mit unix://, http:// oder https:// beginnen"


def _pflicht(wert: str, name: str, fehler: list[str]):
    if name in _UNGUELTIG:
        return
    if not wert.strip():
        fehler.append(f"{name} fehlt.")


def _pruefe(k: Config, fehler: list[str], warnungen: list[str], geheim_pfad: Path, mail_pruefen: bool):
    m = k.mail
    if mail_pruefen:
        _pflicht(m.adresse, "[mail] adresse", fehler)
        _pflicht(m.imap_server, "[mail] imap_server", fehler)
        if not m.erlaubt:
            fehler.append("[mail] erlaubt ist leer – ohne erlaubte Absender würde Kassandra niemandem antworten.")
        if not m.passwort:
            fehler.append(f"Kein Mail-Passwort: [mail] passwort in {geheim_pfad} eintragen.")
    if m.absender_pruefung not in ("aus", "protokollieren", "streng"):
        fehler.append(f"[mail] absender_pruefung: „{m.absender_pruefung}“ – erlaubt sind aus, protokollieren, streng.")
    elif m.absender_pruefung != "streng":
        warnungen.append("[mail] absender_pruefung ist nicht „streng“: gefälschte Absender werden nicht abgewiesen.")
    m.pruefserver = m.pruefserver.strip().lower()
    if m.absender_pruefung == "streng" and not m.pruefserver:
        warnungen.append("[mail] pruefserver fehlt: Setzt der Mailanbieter keinen Prüfvermerk, würde ein gefälschter geglaubt. "
                         "Den Namen zeigt das Protokoll des Dienstes („geprüft von …“).")
    m.login = m.login or m.adresse
    m.smtp_server = m.smtp_server or m.imap_server
    m.erlaubt = [a.strip().lower() for a in m.erlaubt if a.strip()]
    for a in m.erlaubt:
        if "@" not in a:
            fehler.append(f"[mail] erlaubt: „{a}“ ist keine Mail-Adresse.")

    for name, abschnitt in (("sprachmodell", k.sprachmodell), ("embedding", k.embedding),
                            ("reranker", k.reranker)):
        if not abschnitt.adresse.strip():
            _pflicht(abschnitt.adresse, f"[{name}] adresse", fehler)
        else:
            meldung = adresse_pruefen(abschnitt.adresse)
            if meldung:
                fehler.append(f"[{name}] adresse: {meldung}")
        if abschnitt.zeitlimit <= 0:
            fehler.append(f"[{name}] zeitlimit muss größer als 0 sein.")

    s = k.sprachmodell
    _pflicht(s.modell, "[sprachmodell] modell", fehler)
    if s.server not in ("llamacpp", "vllm"):
        fehler.append(f"[sprachmodell] server: „{s.server}“ – erlaubt sind llamacpp und vllm.")
    if s.kontext < 2048:
        fehler.append(f"[sprachmodell] kontext: {s.kontext} ist zu klein, mindestens 2048.")

    for name in ("imap_timeout", "smtp_timeout", "zeitlimit"):
        if getattr(m, name) <= 0:
            fehler.append(f"[mail] {name} muss größer als 0 sein.")

    pl = k.pipeline
    erlaubt = ", ".join(DENKSTUFEN)
    for name, wert in (("analyse", k.analyse.denken), ("werkzeugstufe", k.werkzeugstufe.denken),
                       ("antwort", k.antwort.denken)):
        if wert not in DENKSTUFEN:
            fehler.append(f"[{name}] denken: „{wert}“ – erlaubt sind {erlaubt}.")
    for typ, wert in k.antwort.denken_je_typ.items():
        if typ not in TYPEN:
            fehler.append(f"[antwort] denken_je_typ: unbekannter Typ „{typ}“ – bekannt sind {', '.join(TYPEN)}.")
        elif wert not in DENKSTUFEN:
            fehler.append(f"[antwort] denken_je_typ.{typ}: „{wert}“ – erlaubt sind {erlaubt}.")
    if not 1 <= pl.max_tools <= 5:
        fehler.append(f"[pipeline] max_tools: {pl.max_tools} – erlaubt sind 1 bis 5.")
    aw = k.antwort
    if aw.zeitlimit <= 0 or aw.max_tokens < 256:
        fehler.append("[antwort] zeitlimit muss größer als 0 und max_tokens mindestens 256 sein.")
    if not 0 <= aw.temperatur <= 2:
        fehler.append(f"[antwort] temperatur: {aw.temperatur} – erlaubt ist 0 bis 2.")
    wz = k.werkzeuge
    if not -90 <= wz.breite <= 90 or not -180 <= wz.laenge <= 180:
        fehler.append(f"[werkzeuge] breite/laenge: {wz.breite}/{wz.laenge} sind keine gültigen Koordinaten.")
    if wz.kalender:
        wz.kalender = str(Path(wz.kalender).expanduser())
    an = k.analyse
    if an.zeitlimit <= 0 or an.max_tokens < 128:
        fehler.append("[analyse] zeitlimit muss größer als 0 und max_tokens mindestens 128 sein.")
    if not 1.0 <= an.wiederholungsstrafe <= 2.0:
        fehler.append(f"[analyse] wiederholungsstrafe: {an.wiederholungsstrafe} – erlaubt ist 1.0 bis 2.0.")
    mc = k.memory
    if not 0 <= mc.turns <= 10:
        fehler.append(f"[memory] turns: {mc.turns} – erlaubt sind 0 bis 10.")
    if mc.max_minuten <= 0 or mc.max_zeichen < 200:
        fehler.append("[memory] max_minuten muss größer als 0 und max_zeichen mindestens 200 sein.")
    gk = k.grammatik
    if gk.modus not in ("aus", "protokollieren", "korrigieren"):
        fehler.append(f"[grammatik] modus: „{gk.modus}“ – erlaubt sind aus, protokollieren, korrigieren.")
    elif gk.modus != "aus" and (fehler_adresse := adresse_pruefen(gk.adresse)):
        fehler.append(f"[grammatik] adresse: {fehler_adresse}")
    wk = k.wiki
    if not 50 <= wk.abschnitt_tokens <= 510:
        fehler.append(f"[wiki] abschnitt_tokens: {wk.abschnitt_tokens} – erlaubt sind 50 bis 510 "
                      "(die NPU rechnet mit 512 Tokens, zwei davon sind Sonderzeichen).")
    if not 0 <= wk.ueberlappung <= 0.5 or not 0.3 <= wk.min_fuellung <= 0.95:
        fehler.append("[wiki] ueberlappung: 0 bis 0.5; min_fuellung: 0.3 bis 0.95.")
    if wk.vorfilter < 0 or wk.hintergrund_vorfilter < 0 or wk.hintergrund_abschnitte < 0:
        fehler.append("[wiki] vorfilter, hintergrund_vorfilter, hintergrund_abschnitte: 0 oder mehr.")
    if wk.abschnitte < 1 or wk.vorauswahl < wk.abschnitte or wk.treffer_je_suche < 1:
        fehler.append("[wiki] abschnitte mindestens 1, vorauswahl mindestens so groß wie abschnitte, "
                      "treffer_je_suche mindestens 1.")
    if wk.aktiv and wk.zim.strip() and not wk.tokenizer.strip():
        fehler.append("[wiki] tokenizer fehlt: Pfad zur tokenizer.json von BGE-M3 (oder zu ihrem Ordner), "
                      "z. B. /ai_data/models/BAAI/bge-m3")
    wm = k.wochenmail
    if min(wk.artikel_lesen, wk.hintergrund_artikel_lesen, wk.artikel_max, wk.gegenstaende_max) < 1 or wk.hintergrund_abschnitte_fakten < 0:
        fehler.append("[wiki] artikel_lesen, hintergrund_artikel_lesen, artikel_max, gegenstaende_max: mindestens 1; "
                      "hintergrund_abschnitte_fakten: 0 oder mehr.")
    if wm.tag.strip().capitalize() not in WOCHENTAGE:
        fehler.append(f"[wochenmail] tag: „{wm.tag}“ – erlaubt sind {', '.join(WOCHENTAGE)}.")
    wm.tag = wm.tag.strip().capitalize()
    if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", wm.uhrzeit.strip()):
        fehler.append(f"[wochenmail] uhrzeit: „{wm.uhrzeit}“ – so schreiben: 17:00")
    wm.an = wm.an.strip().lower() or (m.erlaubt[0] if m.erlaubt else "")
    if wm.an and m.erlaubt and wm.an not in m.erlaubt:
        fehler.append(f"[wochenmail] an: {wm.an} steht nicht in [mail] erlaubt.")
    from .regeln import abschaltbar
    if falsch := sorted(set(k.regeln.aus) - abschaltbar()):
        fehler.append(f"[regeln] aus: {', '.join(falsch)} gibt es nicht oder lässt sich nicht abschalten. "
                      "Übersicht: kassandra regeln")
    fk = k.fakten
    if fk.auto not in ("aus", "log", "an"):
        fehler.append(f"[fakten] auto: „{fk.auto}“ – erlaubt sind aus, log, an.")
    if not 1 <= fk.max <= 500 or fk.alle_bis < 0 or fk.auswahl < 1:
        fehler.append("[fakten] max: 1 bis 500; alle_bis mindestens 0; auswahl mindestens 1.")
    if mc.langzeit_max < 1 or mc.langzeit_kandidaten < mc.langzeit_max:
        fehler.append("[memory] langzeit_max mindestens 1, langzeit_kandidaten mindestens so groß wie langzeit_max.")
    if mc.kurzfassung_zeichen < 200 or mc.kurzfassung_tage <= 0:
        fehler.append("[memory] kurzfassung_zeichen mindestens 200; kurzfassung_tage muss größer als 0 sein.")
