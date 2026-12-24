"""Nachschlagen (/kiwix!): ZIM lesen, Abschnitte schneiden, Artikel und Abschnitte wählen, Befehl, Kontext."""

from __future__ import annotations

import asyncio
from datetime import datetime
import re

import numpy as np
import pytest

from kassandra import befehle, config as config_modul
from kassandra.mail import senden
from kassandra.pipeline import kontext, nachschlagen
from kassandra.wiki import rangfolge
from kassandra.wiki.abschnitte import Zerleger
from kassandra.wiki.zim import Artikel, html_zu_text, ist_begriffsklaerung, zusammenfassung
from kassandra.zustand import Analyse, Nachschlag, Zustand, Turn


# --- Attrappen -------------------------------------------------------------------------------

class _Kodiert:
    def __init__(self, offsets):
        self.offsets = offsets


class WortTokenizer:
    """Ein Token je Wort (mit Offsets), wie tokenizers.Tokenizer.encode(..., add_special_tokens=False)."""

    def encode(self, text, add_special_tokens=False):
        return _Kodiert([(m.start(), m.end()) for m in re.finditer(r"\S+", text)])


def _woerter(text: str) -> set[str]:
    return {w.lower().strip(".,:;!?„“\"") for w in text.split()}


class Embedding:
    """Dicht: Wortüberlappung als Vektor über ein festes Vokabular; ColBERT: ein Vektor je Wort."""
    VOKABULAR = ["jagd", "jagen", "beute", "fleisch", "geschichte", "band", "musik", "geld", "sitzen", "zähne"]

    def __init__(self):
        self.dicht_texte = 0

    def _vektor(self, text):
        w = _woerter(text)
        return [1.0 if v in w else 0.0 for v in self.VOKABULAR] + [0.1]

    async def dicht(self, texte):
        self.dicht_texte += len(texte)
        return [self._vektor(t) for t in texte]

    async def colbert(self, texte):
        aus = []
        for t in texte:
            v = np.asarray(self._vektor(t), dtype=np.float32)
            aus.append(np.stack([v / np.linalg.norm(v)] * 2))
        return aus


class Reranker:
    """Anteil der Fragewörter (ab 4 Buchstaben), die im Text vorkommen."""

    def __init__(self):
        self.aufrufe = []

    async def bewerten(self, frage, texte):
        self.aufrufe.append(len(texte))
        fw = {w for w in _woerter(frage) if len(w) >= 4}
        return [len(fw & _woerter(t)) / max(len(fw), 1) for t in texte]


class Zim:
    def __init__(self, artikel: dict[str, str], suche: dict[str, list[str]]):
        self.artikel = artikel          # Titel → Text
        self.suche = suche              # Begriff → Titel

    def titel(self, begriff):
        for t in self.artikel:
            if t.lower() == begriff.lower():
                return Artikel(t, t)
        return None

    def suchen(self, anfrage, anzahl=5):
        return [Artikel(t, t) for t in self.suche.get(anfrage, [])[:anzahl]]

    def laden(self, a):
        return Artikel(a.titel, a.pfad, self.artikel[a.titel], f"https://de.wikipedia.org/wiki/{a.titel}")

    def verweise(self, a):
        """Begriffsklärung: jede Zeile „Ziel, Beschreibung“ nach dem ersten Absatz."""
        aus = []
        for zeile in self.artikel[a.titel].split("\n\n")[1:]:
            ziel = zeile.split(",")[0].strip()
            if ziel in self.artikel:
                aus.append((Artikel(ziel, ziel), zeile))
        return aus


RAUBTIER = ("Raubtiere sind Tiere, die sich von Fleisch ernähren und ihre Beute jagen. " * 3 + "\n\n"
            + "Die Geschichte der Forschung reicht weit zurück und füllt viele Bücher. " * 30 + "\n\n"
            + "Bei der Jagd schleichen viele Raubtiere an ihre Beute heran und packen sie mit den Zähnen. " * 3)
BAND = "Raubtier ist eine schwedische Band, die harte Musik spielt und seit Jahren auf Tour ist." * 3
BANK = "Bank steht für:\n\nSitzbank\n\nKreditinstitut"


def _wk(**aenderungen):
    wk = config_modul.WikiConfig(abschnitt_tokens=60, **aenderungen)
    return wk


# --- ZIM-Text ---------------------------------------------------------------------------------

def test_html_wird_bereinigt():
    pytest.importorskip("bs4")
    html = ('<html><head><link rel="canonical" href="//de.wikipedia.org/wiki/Bank"></head><body>'
            '<div class="mw-parser-output"><div class="hatnote">Dieser Artikel behandelt X.</div>'
            '<p>Eine Bank<sup>[1]</sup> ist ein Kreditinstitut (Geldhaus).</p>'
            '<h2>Geschichte<span class="mw-editsection">[Bearbeiten]</span></h2><table><tr><td>Tabelle</td></tr>'
            '</table><p>' + "Banken gibt es seit dem Mittelalter. " * 10 + '</p><h2>Literatur</h2><p>Ein Buch</p>'
            '</div></body></html>')
    text, url = html_zu_text(html)
    assert url == "https://de.wikipedia.org/wiki/Bank"
    assert text.startswith("Eine Bank ist ein Kreditinstitut (Geldhaus).")
    assert "[1]" not in text and "Bearbeiten" not in text and "Tabelle" not in text and "Dieser Artikel" not in text
    assert "Ein Buch" not in text and "Literatur" not in text
    assert "\n\nGeschichte\n\n" in text


def test_zusammenfassung_und_begriffsklaerung():
    assert zusammenfassung("Dieser Artikel beschreibt X.\n\nX ist ein Ding.") == "X ist ein Ding."
    assert ist_begriffsklaerung("Bank steht für:")
    assert not ist_begriffsklaerung(RAUBTIER[:300])


def test_echte_zim_datei(tmp_path):
    writer = pytest.importorskip("libzim.writer")
    pytest.importorskip("bs4")
    from kassandra.wiki.zim import Zim

    class Seite(writer.Item):
        def __init__(self, pfad, titel, html):
            super().__init__()
            self.p, self.t, self.h = pfad, titel, html

        def get_path(self):
            return self.p

        def get_title(self):
            return self.t

        def get_mimetype(self):
            return "text/html"

        def get_contentprovider(self):
            return writer.StringProvider(self.h)

        def get_hints(self):
            return {writer.Hint.FRONT_ARTICLE: True}

    datei = tmp_path / "t.zim"
    with writer.Creator(str(datei)).config_indexing(True, "deu") as c:
        c.set_mainpath("Künstliche_Intelligenz")
        c.add_metadata("Language", "deu")
        c.add_item(Seite("Künstliche_Intelligenz", "Künstliche Intelligenz",
                         '<div class="mw-parser-output"><p>Künstliche Intelligenz ist ein Teilgebiet der '
                         'Informatik.</p></div>'))
        c.add_redirection("KI", "KI", "Künstliche_Intelligenz", {writer.Hint.FRONT_ARTICLE: True})
        c.add_item(Seite("Mars", "Mars", '<div class="mw-parser-output"><p><b>Mars</b> steht für:</p><ul>'
                         '<li><a href="./Mars_(Planet)">Mars (Planet)</a>, der vierte Planet</li>'
                         '<li><a href="Mars_(Mythologie)#Kult">Mars (Mythologie)</a>, römischer Gott</li>'
                         '<li><a href="https://example.org">fremd</a></li><li><a href="Datei:X.png">Bild</a></li>'
                         '</ul></div>'))
        c.add_item(Seite("Mars_(Planet)", "Mars (Planet)", '<p>Der Mars ist der vierte Planet.</p>'))
        c.add_item(Seite("Mars_(Mythologie)", "Mars (Mythologie)", '<p>Mars ist ein römischer Gott.</p>'))
    zim = Zim(str(datei))
    assert zim.sprache == "de"
    assert zim.titel("ki").titel == "Künstliche Intelligenz"           # Weiterleitung, kurze Begriffe groß
    assert [a.titel for a in zim.suchen("Informatik")] == ["Künstliche Intelligenz"]
    a = zim.laden(zim.titel("KI"))
    assert a.text == "Künstliche Intelligenz ist ein Teilgebiet der Informatik."
    assert a.url.endswith("/K%C3%BCnstliche_Intelligenz")
    mars = zim.laden(zim.titel("Mars"))
    assert mars.begriffsklaerung
    assert [(z.titel, t) for z, t in zim.verweise(mars)] == [
        ("Mars (Planet)", "Mars (Planet), der vierte Planet"), ("Mars (Mythologie)", "Mars (Mythologie), römischer Gott")]


# --- Abschnitte -------------------------------------------------------------------------------

def test_abschnitte_passen_und_enden_an_satzgrenzen():
    z = Zerleger(WortTokenizer(), tokens=60, ueberlappung=0.2, min_fuellung=0.7)
    stuecke = z.zerlegen(RAUBTIER)
    assert len(stuecke) > 3
    assert all(z.zaehlen(s) <= 60 for s in stuecke)
    assert all(z.zaehlen(s) >= 42 for s in stuecke[:-1])             # mindestens 70 % voll
    assert all(s.rstrip().endswith((".", "!", "?")) for s in stuecke[:-1])
    for a, b in zip(stuecke, stuecke[1:]):                           # benachbarte überlappen
        assert b.split(". ")[0] in a


def test_abschnitte_hart_ohne_satzgrenze_und_obergrenze():
    z = Zerleger(WortTokenizer(), tokens=900)
    assert z.tokens == 510                                           # NPU: 512 minus zwei Sonderzeichen
    z = Zerleger(WortTokenizer(), tokens=50)
    stuecke = z.zerlegen("wort " * 200)
    assert all(z.zaehlen(s) <= 50 for s in stuecke) and len(stuecke) >= 4
    assert z.zerlegen("") == []


def test_ohne_doppelte_saetze():
    satz = "Dieser Satz ist lang genug, um doppelt zu zählen."
    text = rangfolge.ohne_doppelte([f"Erster Teil. {satz}", f"{satz} Neuer Satz kommt dazu, auch lang genug."])
    assert text.count(satz) == 1 and "Neuer Satz" in text


# --- Rangfolge --------------------------------------------------------------------------------

def _lauf(frage, begriffe, zim, wk=None, colbert=True):
    zerleger = Zerleger(WortTokenizer(), tokens=60)
    emb, rr = Embedding(), Reranker()
    n = asyncio.run(rangfolge.nachschlagen(frage, begriffe, zim, zerleger, emb, rr, wk or _wk(), colbert=colbert))
    return n, emb, rr


def test_sachartikel_schlaegt_band_und_abschnitte_passen():
    zim = Zim({"Raubtiere": RAUBTIER, "Raubtier (Band)": BAND, "Bank": BANK},
              {"Raubtier": ["Raubtier (Band)", "Raubtiere"]})
    n, emb, rr = _lauf("Wie jagen Raubtiere ihre Beute?", ["Raubtier"], zim)
    assert n.titel == "„Raubtiere“" and n.artikel[0]["url"].endswith("/Raubtiere")
    assert {k["titel"] for k in n.kandidaten} == {"Raubtiere", "Raubtier (Band)"}
    assert all("runde2" in k for k in n.kandidaten)
    a = n.artikel[0]
    assert len(a["abschnitte"]) == 3 and a["abschnitte_gesamt"] > 3
    assert "Jagd" in n.text or "jagen" in n.text
    assert all({"dicht", "colbert", "bewertung"} <= set(x) for x in a["abschnitte"])
    assert n.text.startswith("Raubtiere sind")                       # die Einleitung steht immer vorn
    assert n.text.count("Raubtiere sind Tiere, die sich von Fleisch ernähren") == 1   # ohne Doppelung
    assert "Jagd schleichen" in n.text                               # der passende Abschnitt tief im Artikel
    assert emb.dicht_texte == a["abschnitte_gesamt"] + 1
    assert set(n.zeiten_ms) >= {"suche", "runde1", "runde2", "abschnitte", "embedding", "colbert"}


def test_begriffsklaerung_kommt_nach_hinten():
    zim = Zim({"Bank": BANK + " Geld Geld", "Kreditinstitut": "Ein Kreditinstitut verwaltet Geld und vergibt "
               "Kredite. Bank ist ein anderes Wort dafür." * 2}, {"Bank": ["Kreditinstitut"]})
    n, _, _ = _lauf("Was macht eine Bank mit Geld?", ["Bank"], zim)
    assert n.titel == "„Kreditinstitut“"


def test_nichts_gefunden_unter_der_schwelle():
    zim = Zim({"Raubtier (Band)": BAND}, {"Raubtier": ["Raubtier (Band)"]})
    n, _, _ = _lauf("Wie verdauen Wale Plankton?", ["Raubtier"], zim, wk=_wk(min_bewertung=0.1))
    assert n.titel == "" and n.text == "" and "Schwelle" in n.hinweis
    n, _, _ = _lauf("Frage", ["Gibtsnicht"], Zim({}, {}))
    assert n.hinweis == "kein Artikel zu den Suchbegriffen"


MARS_BK = "Mars steht für:\n\nMars (Mythologie), römischer Kriegsgott\n\nMars (Planet), der vierte Planet des Sonnensystems"
MARS = ("Der Mars ist der vierte Planet im Sonnensystem. Sein Durchmesser ist etwa halb so groß wie der der Erde. " * 2)
MARS_GOTT = "Mars ist der römische Gott des Krieges und Sohn der Juno. Er wurde in Rom verehrt. " * 2
VENUS = ("Die Venus ist der zweite Planet im Sonnensystem. Ihr Durchmesser ist fast so groß wie der der Erde. " * 2)


def test_begriffsklaerung_wird_aufgeloest():
    zim = Zim({"Mars": MARS_BK, "Mars (Planet)": MARS, "Mars (Mythologie)": MARS_GOTT}, {})
    n, _, _ = _lauf("Wie groß ist der Durchmesser vom Planet Mars?", ["Mars"], zim)
    assert n.titel == "„Mars (Planet)“"
    assert {"Mars (Planet)", "Mars (Mythologie)"} <= {k["titel"] for k in n.kandidaten
                                                       if k["weg"] == "begriffsklaerung"}


def test_zwei_gegenstaende_je_ein_artikel():
    zim = Zim({"Mars": MARS_BK, "Mars (Planet)": MARS, "Mars (Mythologie)": MARS_GOTT, "Venus": VENUS,
               "Planet": "Ein Planet ist ein Himmelskörper. Mars und Venus sind Planeten, ihr Durchmesser ist "
                         "verschieden groß." * 2}, {"Mars": ["Planet"], "Venus": ["Planet"]})
    zerleger = Zerleger(WortTokenizer(), tokens=60)
    n = asyncio.run(rangfolge.nachschlagen("Welcher Planet hat den größeren Durchmesser, Mars oder Venus?",
                                           ["Planetenvergleich", "Mars", "Venus"], zim, zerleger, Embedding(),
                                           Reranker(), _wk(), gegenstaende=["Mars", "Venus"]))
    assert [a["titel"] for a in n.artikel] == ["Mars (Planet)", "Venus"]
    assert [a["gegenstand"] for a in n.artikel] == ["Mars", "Venus"]
    assert n.text.startswith("Aus „Mars (Planet)“:") and "Aus „Venus“:" in n.text
    assert {k["gegenstand"] for k in n.kandidaten} == {"Mars", "Venus"}
    assert n.titel == "„Mars (Planet)“ und „Venus“"


def test_ein_gegenstand_bleibt_beim_alten_weg():
    zim = Zim({"Raubtiere": RAUBTIER}, {})
    zerleger = Zerleger(WortTokenizer(), tokens=60)
    n = asyncio.run(rangfolge.nachschlagen("Wie jagen Raubtiere?", ["Raubtiere"], zim, zerleger, Embedding(),
                                           Reranker(), _wk(), gegenstaende=["Raubtiere"]))
    assert n.gegenstaende == [] and len(n.artikel) == 1 and not n.text.startswith("Aus „")


def test_ohne_colbert_und_kurzer_artikel():
    zim = Zim({"Raubtiere": RAUBTIER}, {})
    n, _, _ = _lauf("Wie jagen Raubtiere?", ["Raubtiere"], zim, colbert=False)
    assert n.titel == "„Raubtiere“" and all("colbert" not in x for x in n.artikel[0]["abschnitte"])
    kurz = Zim({"Igel": "Igel sind kleine Säugetiere mit Stacheln."}, {})
    n, emb, _ = _lauf("Was ist ein Igel?", ["Igel"], kurz)
    assert n.text == "Igel sind kleine Säugetiere mit Stacheln." and emb.dicht_texte == 0   # Einleitung = Abschnitt


# --- Befehl, Suchbegriffe, Stufe --------------------------------------------------------------

def test_kiwix_befehl_irgendwo_in_der_mail():
    k = config_modul.Config()
    z = Zustand(frage="Hallo Kassandra,\n/kiwix! Wie jagen Raubtiere?")
    assert not asyncio.run(befehle.erledigt(z, None, k))
    assert z.nachschlagen == "kiwix" and z.frage == "Hallo Kassandra,\nWie jagen Raubtiere?"
    z = Zustand(frage="/KIWIX!")
    assert asyncio.run(befehle.erledigt(z, None, k)) and "Schreibe hinter /kiwix!" in z.antwort
    z = Zustand(frage="Wie jagen Raubtiere?")
    asyncio.run(befehle.erledigt(z, None, k))
    assert z.nachschlagen == ""


def test_suchbegriffe():
    def sb(frage, thema="", begriffe=()):
        z = Zustand(frage=frage)
        z.analyse = Analyse(thema=thema, begriffe=list(begriffe))
        return nachschlagen.suchbegriffe(z)
    assert sb('Was bedeutet „Konfabulation“ und "Bank"?', "x") == ["Konfabulation", "Bank"]
    assert sb("PhysX") == ["PhysX"]
    assert sb("Wie jagen Raubtiere?", "Raubtiere", ["Jagd", "raubtiere", "Beute"]) == ["Raubtiere", "Jagd", "Beute"]
    z = Zustand(frage="Welcher Planet ist größer, Mars oder Venus?")
    z.analyse = Analyse(thema="Planetenvergleich", begriffe=["Mars"], gegenstaende=["Mars", "Venus"])
    assert nachschlagen.suchbegriffe(z) == ["Mars", "Venus", "Planetenvergleich"]
    assert sb("Erzähl mir etwas über Wale.") == ["Erzähl mir etwas über Wale"]


def test_bewertungsfrage_bei_anschlussfrage():
    z = Zustand(frage="Wie tief kann er tauchen?")
    z.analyse = Analyse(thema="Pottwal", begriffe=["Pottwal", "Tauchtiefe"])
    assert nachschlagen.bewertungsfrage(z) == "Pottwal: Wie tief kann er tauchen?"
    z = Zustand(frage="Wie tauchen Pottwale?")
    z.analyse = Analyse(thema="Tauchen", begriffe=["Pottwal"])
    assert nachschlagen.bewertungsfrage(z) == "Wie tauchen Pottwale?"
    assert nachschlagen.bewertungsfrage(Zustand(frage="PhysX")) == "PhysX"
    z = Zustand(frage="Wie tief kann er tauchen?", letzte_turns=[Turn(zeit=datetime(2026, 12, 24), frage="?", antwort="!")])
    z.analyse = Analyse(thema="Tauchtiefe Pottwal", begriffe=["Pottwal", "tauchen"], gegenstaende=["Pottwal"])
    assert nachschlagen.bewertungsfrage(z) == "Pottwal: Wie tief kann er tauchen?"      # „tauchen“ allein genügt nicht
    z.frage = "Wie tief tauchen Pottwale?"
    assert nachschlagen.bewertungsfrage(z) == z.frage
    z.frage, z.analyse.gesucht = "Wir waren am Meer und haben viel gesehen. " * 30, "maximale Tauchtiefe des Pottwals"
    assert nachschlagen.bewertungsfrage(z) == "maximale Tauchtiefe des Pottwals"                # lange Mail: nur das Gesuchte
    z.analyse.gesucht = "nichts"
    assert len(nachschlagen.bewertungsfrage(z)) <= nachschlagen.MAX_FRAGE + 20


def test_stufe_ohne_lexikon_und_kontext():
    k = config_modul.Config()
    z = Zustand(frage="Wie jagen Raubtiere?", nachschlagen="kiwix")
    asyncio.run(nachschlagen.ausfuehren(z, None, None, None, k))
    assert z.nachschlag.hinweis == "Nachschlagewerk nicht eingerichtet"
    text = kontext.bauen(z)
    assert "gerade nicht verfügbar" in text and "Erfinde keine Fakten" in text

    z = Zustand(frage="Wie jagen Raubtiere?", nachschlagen="kiwix")
    z.nachschlag = Nachschlag(quelle="kiwix", text="Raubtiere jagen ihre Beute.",
                              artikel=[{"titel": "Raubtiere", "url": "https://de.wikipedia.org/wiki/Raubtiere",
                                        "gegenstand": "", "abschnitte": [], "abschnitte_gesamt": 1}])
    text = kontext.bauen(z)
    assert "Nachschlagewerk: Wikipedia, Artikel „Raubtiere“" in text and "Hauptquelle dieser Antwort" in text
    assert any("Quelle: Wikipedia, „Raubtiere“" in zeile for zeile, _ in senden.signatur(z))


def test_stufe_meldet_fehler_und_antwort_geht_weiter():
    class KaputtesZim(Zim):
        def titel(self, begriff):
            raise OSError("Datei weg")

    class Lex:
        zim, zerleger = KaputtesZim({}, {}), Zerleger(WortTokenizer())

    k = config_modul.Config()
    z = Zustand(frage="PhysX", nachschlagen="kiwix")
    asyncio.run(nachschlagen.ausfuehren(z, Lex(), Embedding(), Reranker(), k))
    assert z.schritte[0].fehler == "OSError: Datei weg" and "fehlgeschlagen" in z.nachschlag.hinweis


def test_config_wiki():
    k = config_modul.Config()
    assert k.wiki.abschnitt_tokens == 500 and k.wiki.min_bewertung == 0.005


# --- Vorfilter --------------------------------------------------------------------------------

def test_vorfilter_trigramme_finden_beugung_und_komposita():
    from kassandra.wiki import vorfilter
    abschnitte = ["Die Tauchtiefe der Pottwale liegt über tausend Metern.",
                  "Der Kopf des Pottwals ist groß und rechteckig.",
                  "Kartoffeln wachsen unter der Erde."]
    werte = vorfilter.bewerten("Wie tief tauchen Pottwale?", abschnitte)
    assert vorfilter.raenge(werte) == [1, 2, 3]
    assert vorfilter.bewerten("Frage", []) == []


def test_vorfilter_begrenzt_das_embedding():
    zim = Zim({"Raubtiere": RAUBTIER}, {})
    n, emb, _ = _lauf("Wie jagen Raubtiere ihre Beute?", ["Raubtiere"], zim, wk=_wk(vorfilter=6))
    a = n.artikel[0]
    assert a["abschnitte_gesamt"] > 6 and emb.dicht_texte == 6 + 1                 # Frage + 6 Abschnitte
    assert all(x["stichwort_rang"] <= 6 for x in a["abschnitte"])
    assert "vorfilter" in n.zeiten_ms
    n, emb, _ = _lauf("Wie jagen Raubtiere ihre Beute?", ["Raubtiere"], zim, wk=_wk(vorfilter=0))
    assert emb.dicht_texte == n.artikel[0]["abschnitte_gesamt"] + 1                # aus: alle
    assert all("stichwort_rang" in x for x in n.artikel[0]["abschnitte"])          # Rang trotzdem protokolliert


def test_vergleich_folgt_links_einer_liste_ohne_begriffsklaerung():
    liste = ("Thomaskirche ist der Name vieler Kirchen, die dem Apostel Thomas geweiht sind, in Deutschland und "
             "anderswo.\n\nThomaskirche (Leipzig), Kirche in Leipzig\n\nThomaskirche (Erfurt), Kirche in Erfurt")
    zim = Zim({"Thomaskirche": liste,
               "Thomaskirche (Leipzig)": "Die Thomaskirche in Leipzig wurde gebaut im Mittelalter. Bach war dort "
                                         "Kantor. " * 3,
               "Thomaskirche (Erfurt)": "Die Thomaskirche in Erfurt ist eine Kirche. " * 3,
               "Bach": "Johann Sebastian Bach war Komponist und Kantor in Leipzig. " * 3}, {})
    zerleger = Zerleger(WortTokenizer(), tokens=60)
    n = asyncio.run(rangfolge.nachschlagen("Wann wurde die Thomaskirche in Leipzig gebaut, wo Bach Kantor war?",
                                           ["Bach", "Thomaskirche"], zim, zerleger, Embedding(), Reranker(),
                                           _wk(min_bewertung=0.3), gegenstaende=["Bach", "Thomaskirche"]))
    assert [a["titel"] for a in n.artikel] == ["Bach", "Thomaskirche (Leipzig)"]


# --- Hintergrund (impliziter Modus) ------------------------------------------------------------

def test_hintergrund_wann():
    k = config_modul.Config()

    def modus(typ, tools=(), befehl="", thema="Pottwal"):
        z = Zustand(frage="Wie tief tauchen Pottwale?", nachschlagen=befehl)
        z.analyse = Analyse(typ=typ, tools=list(tools), thema=thema)
        return nachschlagen.hintergrund_modus(z, k)
    assert modus("faktenfrage") == "hintergrund" and modus("beschreibung") == "hintergrund"
    assert modus("bewertung") == "nachfrage"
    assert modus("berechnung") == "" and modus("frage") == "" and modus("abschluss") == ""
    assert modus("faktenfrage", tools=["weather"]) == ""               # Werkzeug geht vor
    assert modus("faktenfrage", befehl="kiwix") == ""                  # das ist dann der explizite Modus
    assert modus("faktenfrage", thema="") == ""
    k.wiki.hintergrund = False
    assert modus("faktenfrage") == ""


def test_hintergrund_nur_einleitung_bei_faktenfrage_und_im_kontext():
    k = config_modul.Config()

    class Lex:
        zim = Zim({"Raubtiere": RAUBTIER}, {})
        zerleger = Zerleger(WortTokenizer(), tokens=60)

    emb = Embedding()
    z = Zustand(frage="Wie jagen Raubtiere ihre Beute?")
    z.analyse = Analyse(typ="faktenfrage", thema="Raubtiere", gegenstaende=["Raubtiere"])
    asyncio.run(nachschlagen.ausfuehren(z, Lex(), emb, Reranker(), k))
    n = z.nachschlag
    assert n.modus == "hintergrund" and n.artikel[0]["abschnitte"] == [] and emb.dicht_texte == 0
    assert n.text == RAUBTIER.split("\n\n")[0].strip()
    text = kontext.bauen(z)
    assert "Hintergrund aus der Wikipedia, Artikel „Raubtiere“ (ergänzend" in text and "KEINE primäre Quelle" in text
    assert "Hauptquelle dieser Antwort" not in text
    sig = senden.signatur(z)
    assert any(zeile.startswith("Hintergrund: Wikipedia") and klein for zeile, klein in sig)

    z = Zustand(frage="Wie jagen Raubtiere ihre Beute?")                  # beschreibung: mit Abschnitten
    z.analyse = Analyse(typ="beschreibung", thema="Raubtiere", gegenstaende=["Raubtiere"])
    asyncio.run(nachschlagen.ausfuehren(z, Lex(), Embedding(), Reranker(), k))
    assert len(z.nachschlag.artikel[0]["abschnitte"]) == 2

    z = Zustand(frage="Ich mag Raubtiere.")                               # bewertung: nur bei Nachfrage
    z.analyse = Analyse(typ="bewertung", thema="Raubtiere")
    asyncio.run(nachschlagen.ausfuehren(z, Lex(), Embedding(), Reranker(), k))
    assert z.nachschlag.modus == "nachfrage" and "nur bei Nachfrage" in kontext.bauen(z)


def test_hintergrund_ohne_treffer_bleibt_still():
    k = config_modul.Config()

    class Lex:
        zim = Zim({}, {})
        zerleger = Zerleger(WortTokenizer())

    z = Zustand(frage="Was ist ein Flubberwackel?")
    z.analyse = Analyse(typ="faktenfrage", thema="Flubberwackel")
    asyncio.run(nachschlagen.ausfuehren(z, Lex(), Embedding(), Reranker(), k))
    assert z.nachschlag.modus == "hintergrund" and z.nachschlag.text == ""
    text = kontext.bauen(z)
    assert "Nachschlagewerk" not in text and "Wikipedia" not in text
    z = Zustand(frage="Was ist ein Flubberwackel?")
    z.analyse = Analyse(typ="faktenfrage", thema="Flubberwackel")
    asyncio.run(nachschlagen.ausfuehren(z, None, None, None, k))           # kein Lexikon: gar nichts
    assert z.nachschlag is None and not z.schritte


def test_kurzer_erster_absatz_ist_keine_begriffsklaerung():
    text = "Kibo mit dem Uhuru Peak\n\n" + "Der Kilimandscharo ist mit 5895 m der höchste Berg Afrikas. " * 2
    a = Artikel("Kilimandscharo", "Kilimandscharo", text)
    assert not a.begriffsklaerung
    assert a.zusammenfassung.startswith("Der Kilimandscharo ist")
    b = Artikel("Bank", "Bank", "Bank steht für:\n\nSitzbank, ein Möbelstück für mehrere Personen zum Sitzen im Freien")
    assert b.begriffsklaerung


def test_grosse_vorauswahl_spart_das_embedding():
    zim = Zim({"Raubtiere": RAUBTIER}, {})
    n, emb, _ = _lauf("Wie jagen Raubtiere ihre Beute?", ["Raubtiere"], zim, wk=_wk(vorfilter=6, vorauswahl=6))
    a = n.artikel[0]["abschnitte"]
    assert emb.dicht_texte == 0 and len(a) == 3 and all("bewertung" in x and "dicht" not in x for x in a)
    assert "Jagd schleichen" in n.text and not {"embedding", "colbert"} & set(n.zeiten_ms)


# --- Hineinlesen ------------------------------------------------------------------------------

FUELL = "Weitere Angaben stehen hier ohne Bezug zum Thema und füllen den Platz. " * 12
URANUS = {"Uranus": "Uranus ist ein großer Planet weit draußen im Sonnensystem und kalt.\n\n" + FUELL
                    + "\n\nBekannte Monde von Uranus: 29, die ersten entdeckte Herschel.\n\n" + FUELL,
          "Portia": "Portia gehört zu den Monde genannten Begleitern von Uranus und ist klein.\n\n" + FUELL,
          "Honda": "Honda baut Motorräder und Autos und sitzt in der Stadt Tokio in Japan.\n\n" + FUELL}


def _lesen(frage, begriffe, zim, gegenstaende=None, **k):
    return asyncio.run(rangfolge.nachschlagen(frage, begriffe, zim, Zerleger(WortTokenizer(), 20, 0.0), Embedding(), Reranker(),
                                              _wk(vorfilter=0, **k), gegenstaende=gegenstaende))


def test_hineinlesen_findet_den_artikel_ueber_seinen_abschnitt():
    zim = Zim(URANUS, {"Monde": ["Portia", "Uranus", "Honda"]})
    frage = "Wieviele Monde Uranus erste entdeckte?"
    assert _lesen(frage, ["Monde"], zim).titel == "„Portia“"                             # nach der Einleitung
    n = _lesen(frage, ["Monde"], zim, artikel_lesen=3, abschnitte=2)
    assert n.titel == "„Uranus“" and "29" in n.text and n.text.startswith("Uranus ist ein großer Planet")
    assert "embedding" not in n.zeiten_ms and "hineinlesen" in n.zeiten_ms and n.artikel[0]["abschnitte"][0]["bewertung"] > 0.5


def test_weitere_artikel_nur_wenn_gut_genug():
    zim = Zim(URANUS, {"Monde": ["Portia", "Uranus", "Honda"]})
    n = _lesen("Monde Uranus?", ["Monde"], zim, artikel_lesen=3, abschnitte=4, artikel_max=3)
    assert {a["titel"] for a in n.artikel} == {"Uranus", "Portia"} and "Aus „Portia“:" in n.text and "Honda" not in n.text
    n = _lesen("Monde Uranus?", ["Monde"], zim, artikel_lesen=3, abschnitte=4)
    assert len(n.artikel) == 1
    n = _lesen("Kartoffelsuppe kochen?", ["Monde"], zim, artikel_lesen=3)
    assert n.artikel == [] and "kein Artikel mit passendem Abschnitt" in n.hinweis


def test_drei_gegenstaende_je_ein_artikel():
    zim = Zim(URANUS, {})
    n = _lesen("Was verbindet sie?", [], zim, ["Uranus", "Portia", "Honda"], artikel_lesen=2, abschnitte=5, gegenstaende_max=3)
    assert [a["gegenstand"] for a in n.artikel] == ["Uranus", "Portia", "Honda"]
    assert all(len(a["abschnitte"]) <= 2 for a in n.artikel)
    assert len(_lesen("Was verbindet sie?", [], zim, ["Uranus", "Portia", "Honda"], artikel_lesen=2).artikel) == 2
