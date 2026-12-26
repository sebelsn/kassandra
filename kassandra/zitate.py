"""kassandra zitate WIKIQUOTE.ZIM – sammelt Zitate der gewünschten Autoren in <datenordner>/zitate.txt.

Die Wochenmail setzt daraus jede Woche eines unter den Text. Wortlaut, Autor und Quelle kommen immer aus dieser Datei, nie vom
Modell. Gibt es sie nicht, endet die Mail ohne Zitat. Sie ist zum Bearbeiten da: Zeilen löschen oder eigene dazuschreiben.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date
from pathlib import Path

from . import config as config_modul

AUTOREN = "zitate-autoren.txt"
MAX_ZEICHEN = 200
MAX_QUELLE = 90
_NICHT = re.compile(r"zugeschrieben|zweifelhaft|mit Bezug|Zitate über|Weblinks|Einzelnachweise|Werbespr", re.I)
_ZITAT = re.compile(r"""^["„“»](.+?)["“”«]\s*[-–—]\s*(.+)$""")

_FUNDSTELLE = re.compile(r"\s(?=(?:In|Aus): |Hrsg|hrsg|ISBN|https?:|books\.google)|\s\S+\.(?:de|org|com)\b")


def datei(k: config_modul.Config) -> Path:
    return k.datenordner / "zitate.txt"


def laden(k: config_modul.Config) -> list[list[str]]:
    """[Zitat, Autor, Quelle] je Zeile; Leerzeilen und # zählen nicht."""
    if not datei(k).is_file():
        return []
    zeilen = [z.strip() for z in datei(k).read_text(encoding="utf-8").splitlines()]
    teile = [[t.strip() for t in z.split("|")] for z in zeilen if z and not z.startswith("#")]
    return [(t + [""])[:3] for t in teile if len(t) >= 2 and t[0] and t[1]]


def der_woche(k: config_modul.Config, montag: date) -> str:
    """Eines je Woche, in fester zufälliger Reihenfolge: Keines wiederholt sich, bevor alle dran waren."""
    alle = sorted(laden(k), key=lambda z: hashlib.sha256(z[0].encode()).hexdigest())
    if not alle:
        return ""
    text, autor, quelle = alle[montag.toordinal() // 7 % len(alle)]
    text = re.sub(r"\s*//\s*", "\n", text)
    return f"„{text}“\n– {autor}" + (f", {quelle}" if quelle else "")


def _quelle(text: str) -> str:
    """Werk und Fundstelle, ohne Sammelband, Herausgeber, ISBN und Links, auf ein lesbares Maß gekürzt."""
    text = re.sub(r"^((In|Aus): |s:|Hrsg\.? )", "", text)
    text = _FUNDSTELLE.split(text)[0].strip(" ,.;:(/")
    if len(text) > MAX_QUELLE:
        text = text[:MAX_QUELLE].rsplit(" ", 1)[0].rstrip(" ,.;:(") + " …"
    return text


def sammeln(zim: Path, autoren: list[str]) -> list[list[str]]:
    """Alle belegten, kurzen Zitate dieser Autoren, von ihren eigenen Seiten und von den Themenseiten."""
    from bs4 import BeautifulSoup
    from libzim.reader import Archive

    archiv, gefunden = Archive(zim), {}
    for nr in range(archiv.all_entry_count):
        eintrag = archiv.get_entry_by_id(nr)
        if eintrag.is_redirect or not (inhalt := eintrag.get_item()).mimetype.startswith("text/html"):
            continue
        eigene = eintrag.title if eintrag.title in autoren else ""
        rubrik = ""
        for x in BeautifulSoup(bytes(inhalt.content), "html.parser").find_all(["h2", "li"]):
            if x.name == "h2":
                rubrik = x.get_text(" ", strip=True)
                continue
            if x.find_parent("li") or _NICHT.search(rubrik):
                continue
            m = _ZITAT.match(re.sub(r"\s+", " ", x.get_text()).strip())
            if m is None or len(m[1]) > MAX_ZEICHEN:
                continue
            autor = next((a for a in autoren if m[2].startswith(a)), "")
            quelle = _quelle(m[2][len(autor):].strip(" ,.:;"))
            schluessel = re.sub(r"\W+", "", m[1]).lower()
            if (autor or eigene) and quelle and (autor or schluessel not in gefunden):
                gefunden[schluessel] = [t.replace("|", "/") for t in (m[1].strip(), autor or eigene, quelle)]
    return sorted(gefunden.values(), key=lambda z: (autoren.index(z[1]), z[0]))


def ausfuehren(pfad_config: str | None, zim: str) -> int:
    try:
        k = config_modul.lade(pfad_config, mail_pruefen=False)
    except config_modul.ConfigFehler as e:
        for f in e.fehler:
            print(f"✗ {f}")
        return 1
    namen, ziel = Path(k.datei).parent / AUTOREN, datei(k)
    if not namen.is_file():
        print(f"✗ {namen} fehlt. Vorlage: cp zitate-autoren.beispiel.txt {namen}")
        return 1
    if not Path(zim).is_file():
        print(f"✗ {zim} nicht gefunden.")
        return 1
    if ziel.exists():
        print(f"✗ {ziel} gibt es schon, vielleicht mit deinen Änderungen. Zum Neubauen erst löschen.")
        return 1
    autoren = [z.strip() for z in namen.read_text(encoding="utf-8").splitlines() if z.strip() and not z.startswith("#")]
    zitate = sammeln(Path(zim), autoren)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text("# Zitat | Autor | Quelle – Zeilen löschen oder eigene dazuschreiben. // ist ein Zeilenumbruch.\n"
                    + "".join(" | ".join(z) + "\n" for z in zitate), encoding="utf-8")
    for a in autoren:
        print(f"{sum(z[1] == a for z in zitate):4}  {a}")
    print(f"{len(zitate)} Zitate in {ziel}")
    return 0
