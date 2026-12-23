"""Die Wikipedia als ZIM-Datei (Kiwix), direkt mit libzim gelesen: Suche, Titel, bereinigter Text.

Hinweisbausteine, Navigation, Bearbeiten-Links und der Anhang ab „Literatur“/„Weblinks“ fallen weg.
libzim und beautifulsoup4 sind optional (pip install -e '.[kiwix]') und werden erst beim Öffnen geladen.
Alles hier ist blockierend: Aufrufer nutzen asyncio.to_thread.
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass

_BLOECKE = ["p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "br", "dd", "dt"]
_ABSAETZE = {"p", "h1", "h2", "h3", "h4", "h5", "h6"}
_WEG_TAGS = ["table", "sup", "style", "script", "figure"]
_WEG_KLASSEN = ["div.hatnote", "div.dablink", "div.rellink", "div.navbox", "div.mw-empty-elt",
                "span.mw-editsection", "div.mw-editsection"]
_ANHANG = re.compile(
    r"^(?:Literatur|Weblinks|Einzelnachweise|Siehe auch|Anmerkungen|Fußnoten|Einzelbelege)\s*$", re.M)
_HINWEIS = re.compile(
    r"^(?:Dieser Artikel|Dieser Text|Weitere Bedeutungen|Für andere|Zur gleichnamigen|Hauptartikel|"
    r"Nicht zu verwechseln)", re.I)
_BANNER = re.compile(r"^\s*(Wikipedia|Portal|Hilfe|Kategorie|Vorlage|Spezial|Datei|Benutzer)\s*:\s*\S", re.I)
_BEGRIFFSKLAERUNG = re.compile(
    r"(steht für|stehen für|bezeichnet|bezeichnen|ist der Name von|ist (?:der|ein) Familienname|"
    r"ist (?:der|ein) Nachname)\s*:?\s*$", re.I)


@dataclass
class Artikel:
    titel: str
    pfad: str
    text: str = ""          # bereinigter Volltext, Absätze durch Leerzeilen getrennt
    url: str = ""

    @property
    def zusammenfassung(self) -> str:
        return zusammenfassung(self.text)

    @property
    def begriffsklaerung(self) -> bool:
        return ist_begriffsklaerung(erster_absatz(self.text))


def _saeubern(text: str) -> str:
    text = text.replace("\xa0", " ").replace("\u200b", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _ohne_anhang(text: str) -> str:
    m = _ANHANG.search(text)
    return text[:m.start()].rstrip() if m and m.start() > 200 else text


def _ohne_banner(text: str) -> str:
    zeilen = text.split("\n")
    i = 0
    while i < len(zeilen) and (not zeilen[i].strip() or _BANNER.match(zeilen[i])):
        i += 1
    rest = "\n".join(zeilen[i:]).strip()
    return rest or text


def html_zu_text(html: str) -> tuple[str, str]:
    """(bereinigter Text, kanonische URL oder "")."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    url = ""
    kanonisch = soup.find("link", rel="canonical")
    if kanonisch and kanonisch.get("href"):
        url = kanonisch["href"]
        if url.startswith("//"):
            url = "https:" + url
    inhalt = soup.find("div", class_="mw-parser-output") or soup
    for tag in list(inhalt.find_all(_WEG_TAGS)):
        if not tag.decomposed:
            tag.decompose()
    for auswahl in _WEG_KLASSEN:
        for tag in list(inhalt.select(auswahl)):
            if not tag.decomposed:
                tag.decompose()
    for block in inhalt.find_all(_BLOECKE):
        block.append("\n\n" if block.name in _ABSAETZE else "\n")
    # get_text("") statt " ": kein Leerzeichen vor Satzzeichen und Klammern
    return _ohne_banner(_ohne_anhang(_saeubern(inhalt.get_text("")))), url


def erster_absatz(text: str) -> str:
    """Erster Absatz, der kein Hinweisbaustein („Dieser Artikel beschreibt …“) ist – so kurz er auch ist
    („Bank steht für:“). Daran wird eine Begriffsklärung erkannt."""
    absaetze = [a.strip() for a in text.split("\n\n") if a.strip()]
    for a in absaetze:
        if not _HINWEIS.match(a):
            return a
    return absaetze[0] if absaetze else ""


MIN_ZUSAMMENFASSUNG = 60


def zusammenfassung(text: str) -> str:
    """Erster inhaltlicher Absatz: kein Hinweisbaustein und nicht nur eine kurze Zeile (Bildunterschrift, Rest
    einer Infobox). Gibt es keinen längeren, der erste Absatz."""
    absaetze = [a.strip() for a in text.split("\n\n") if a.strip()]
    for a in absaetze:
        if not _HINWEIS.match(a) and len(a) >= MIN_ZUSAMMENFASSUNG:
            return a
    return erster_absatz(text)


def ist_begriffsklaerung(absatz: str) -> bool:
    """Begriffsklärungsseite: der erste Absatz endet mit „steht für:“, „bezeichnet:“ o. ä.
    Die Länge sagt nichts: Auch Artikel wie „Kilimandscharo“ beginnen mit einem sehr kurzen Absatz."""
    z = (absatz or "").strip()
    erste = z.split("\n", 1)[0].strip()
    return bool(_BEGRIFFSKLAERUNG.search(erste)) or bool(_BEGRIFFSKLAERUNG.search(z[:120]))


class Zim:
    """Eine geöffnete ZIM-Datei. Speicher wird nur eingeblendet (mmap), das Öffnen ist billig."""

    def __init__(self, pfad: str):
        from libzim.reader import Archive
        self.archiv = Archive(pfad)
        self.sprache = self._sprache()
        self._texte: dict[str, Artikel] = {}         # Pfad → Artikel, für die Dauer des Prozesses klein gehalten

    def _sprache(self) -> str:
        try:
            wert = self.archiv.get_metadata("Language")
            wert = wert.decode("utf-8") if isinstance(wert, bytes) else wert
            return {"deu": "de", "eng": "en"}.get(wert[:3], wert[:2])
        except Exception:
            return "de"

    @property
    def eintraege(self) -> int:
        return self.archiv.article_count

    def _aufloesen(self, eintrag, max_schritte: int = 5):
        """Weiterleitungen folgen, z. B. „KI“ → „Künstliche Intelligenz“."""
        n = 0
        while eintrag.is_redirect and n < max_schritte:
            eintrag = eintrag.get_redirect_entry()
            n += 1
        return eintrag

    def titel(self, begriff: str) -> Artikel | None:
        """Artikel mit genau diesem Titel (Großschreibung am Anfang, kurze Begriffe ganz groß, Unterstriche probiert)."""
        b = " ".join((begriff or "").split())
        if not b:
            return None
        kandidaten = []
        for t in (b, b[:1].upper() + b[1:], b.upper() if len(b) <= 4 else b):   # „ki“ → „KI“
            for v in (t, t.replace(" ", "_")):
                if v not in kandidaten:
                    kandidaten.append(v)
        for pfad in kandidaten:
            try:
                if self.archiv.has_entry_by_path(pfad):
                    e = self._aufloesen(self.archiv.get_entry_by_path(pfad))
                    return Artikel(e.title, e.path)
            except Exception:
                continue
        return None

    def suchen(self, anfrage: str, anzahl: int = 5) -> list[Artikel]:
        """Volltextsuche der ZIM-Datei; zwei Weiterleitungen auf denselben Artikel zählen einmal."""
        from libzim.search import Query, Searcher
        treffer = Searcher(self.archiv).search(Query().set_query(anfrage))
        aus, gesehen = [], set()
        for t in treffer.get_results(0, anzahl):
            e = self._aufloesen(self.archiv.get_entry_by_path(t.path))
            if e.path not in gesehen:
                gesehen.add(e.path)
                aus.append(Artikel(e.title, e.path))
        return aus

    def _pfad_von_link(self, href: str) -> str | None:
        """Link im Artikel-HTML → Pfad in der ZIM-Datei (relativ, URL-kodiert, evtl. mit altem Namensraum „A/“)."""
        h = urllib.parse.unquote(href.split("#", 1)[0].split("?", 1)[0]).strip()
        if not h or "://" in h or h.startswith("//"):
            return None
        while h.startswith("./") or h.startswith("../"):
            h = h[2:] if h.startswith("./") else h[3:]
        for p in (h, h[2:] if h.startswith("A/") else None):
            if p and ":" not in p.split("/")[-1][:12] and self.archiv.has_entry_by_path(p):
                return p
        return None

    def verweise(self, a: Artikel, max_anzahl: int = 25) -> list[tuple[Artikel, str]]:
        """Die verlinkten Artikel einer Begriffsklärungsseite, je mit der Zeile, in der der Link steht
        („Mars (Planet), der vierte Planet des Sonnensystems“). Weiterleitungen aufgelöst, jeder nur einmal."""
        from bs4 import BeautifulSoup
        e = self._aufloesen(self.archiv.get_entry_by_path(a.pfad))
        soup = BeautifulSoup(bytes(e.get_item().content).decode("utf-8", errors="replace"), "html.parser")
        inhalt = soup.find("div", class_="mw-parser-output") or soup
        aus, gesehen = [], {e.path}
        for link in inhalt.find_all("a", href=True):
            pfad = self._pfad_von_link(link["href"])
            if pfad is None:
                continue
            ziel = self._aufloesen(self.archiv.get_entry_by_path(pfad))
            if ziel.path in gesehen:
                continue
            gesehen.add(ziel.path)
            zeile = link.find_parent(["li", "p", "dd"]) or link
            aus.append((Artikel(ziel.title, ziel.path), _saeubern(zeile.get_text(""))[:200]))
            if len(aus) >= max_anzahl:
                break
        return aus

    def laden(self, a: Artikel) -> Artikel:
        """Liest und bereinigt den Text des Artikels."""
        if a.pfad in self._texte:
            return self._texte[a.pfad]
        e = self._aufloesen(self.archiv.get_entry_by_path(a.pfad))
        html = bytes(e.get_item().content).decode("utf-8", errors="replace")
        text, url = html_zu_text(html)
        if not url:
            url = (f"https://{self.sprache}.wikipedia.org/wiki/"
                   f"{urllib.parse.quote(e.title.replace(' ', '_'), safe='')}")
        artikel = Artikel(e.title, e.path, text, url)
        if len(self._texte) >= 64:
            self._texte.pop(next(iter(self._texte)))
        self._texte[a.pfad] = artikel
        return artikel
