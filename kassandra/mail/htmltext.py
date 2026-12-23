"""HTML einer Mail zu lesbarem Text. Nur für Mails ohne brauchbaren Klartext-Teil.

Zitate (<blockquote>) bekommen „>“ vor jede Zeile, damit die Zitaterkennung in lesen.py für beide Formen gilt.
Unsichtbares (Stile, Skripte, display:none) fällt weg: Der Nutzer hat es auch nicht gesehen.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

_BLOCK = {"p", "div", "li", "ul", "ol", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
          "header", "footer", "blockquote", "pre", "hr"}
_LEER = {"br", "hr", "img", "meta", "link", "input", "col", "area", "base", "embed", "source", "track", "wbr"}
_UNSICHTBAR = {"style", "script", "head", "title", "template"}


class _Leser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.zeilen: list[tuple[int, str]] = [(0, "")]       # (Zitattiefe, Text)
        self.offen: list[tuple[str, bool]] = []              # (Element, unsichtbar?)
        self.zitat = 0

    def _umbruch(self):
        if self.zeilen[-1][1].strip():
            self.zeilen.append((self.zitat, ""))
        else:
            self.zeilen[-1] = (self.zitat, "")

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag in _BLOCK:
            self._umbruch()
        if tag == "p" or re.fullmatch(r"h[1-6]", tag):
            self.zeilen.append((self.zitat, ""))
        if tag == "br":
            self.zeilen.append((self.zitat, ""))
        if tag in _LEER:
            return
        versteckt = tag in _UNSICHTBAR or "hidden" in a or bool(re.search(r"display\s*:\s*none", a.get("style", ""), re.I))
        self.offen.append((tag, versteckt))
        if tag == "blockquote":
            self.zitat += 1
            self.zeilen.append((self.zitat, ""))
        if tag == "li":
            self.handle_data("- ")

    def handle_endtag(self, tag):
        if not any(t == tag for t, _ in self.offen):
            return
        while self.offen:                                    # auch nicht geschlossene Elemente darin beenden
            t, _ = self.offen.pop()
            if t == "blockquote":
                self.zitat -= 1
            if t == tag:
                break
        if tag in _BLOCK:
            self._umbruch()

    def handle_data(self, daten):
        if any(versteckt for _, versteckt in self.offen):
            return
        tiefe, bisher = self.zeilen[-1]
        neu = re.sub(r"\s+", " ", daten.replace("\u200b", "").replace("\u00ad", ""))
        self.zeilen[-1] = (tiefe, bisher + (neu.lstrip() if not bisher else neu))


def lesen(html: str) -> str:
    leser = _Leser()
    leser.feed(html)
    leser.close()
    zeilen = [(">" * tiefe + " " if tiefe else "") + re.sub(r" {2,}", " ", text).strip() for tiefe, text in leser.zeilen]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(z.rstrip() for z in zeilen)).strip()
