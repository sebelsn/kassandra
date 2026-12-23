"""Wörterbuch (Wiktionary): deutscher Teil, Aufräumen, Grundform, Befehl /dict!, Stufe und Kontext."""

from __future__ import annotations

import asyncio

from kassandra import befehle, config as config_modul
from kassandra.mail import senden
from kassandra.pipeline import kontext, woerterbuch as stufe
from kassandra.wiki import woerterbuch
from kassandra.wiki.zim import Artikel
from kassandra.zustand import Analyse, Zustand

# so liefert zim.Zim.laden() einen Wiktionary-Eintrag (Probe 21.12.2026, gekürzt)
BANK = """Siehe auch:
bank

Bank (Deutsch)

Substantiv, f, Bänke

Worttrennung:

Bank, Plural: Bän·ke

Aussprache:

IPA: [baŋk]

Hörbeispiele: Bank, Bank (Österreich)

Bedeutungen:

[1] Sitz- oder Ablagegelegenheit für mehrere Personen oder Dinge nebeneinander

[2] geologische Formation

Herkunft:

mittelhochdeutsch banc, althochdeutsch bank

Beispiele:

[1] Sollen wir uns auf diese Bank setzen?

[1] Zweites Beispiel.

[1] Drittes Beispiel.

Redewendungen:

etwas auf die lange Bank schieben – immer wieder auf einen späteren Zeitpunkt verschieben

Übersetzungen

[1] Sitz- oder Ablagegelegenheit für mehrere Personen oder Dinge nebeneinander

Referenzen und weiterführende Informationen:
[1] Duden online „Bank“

Quellen:

↑ Kluge, Seite 88.

Substantiv, f, Banken

Worttrennung:

Bank, Plural: Ban·ken

Bedeutungen:

[1] Finanzwesen: Geldinstitut für Finanzdienstleistungen

Bank (Englisch)

Substantiv

Bedeutungen:

[1] englische Bedeutung"""

GING = """ging (Deutsch)

Konjugierte Form

Worttrennung:

ging

Grammatische Merkmale:

1. Person Singular Indikativ Präteritum Aktiv des Verbs gehen

Ähnliche Wörter (Deutsch):

ähnlich geschrieben: Gong"""

GEHEN = """gehen (Deutsch)

Verb

Bedeutungen:

[1] sich zu Fuß fortbewegen"""

ENGLISCH = """bank (Englisch)

Substantiv

Bedeutungen:

[1] Ufer"""


class Zim:
    def __init__(self, eintraege):
        self.eintraege = eintraege

    def titel(self, begriff):
        for v in (begriff, begriff[:1].upper() + begriff[1:]):
            if v in self.eintraege:
                return Artikel(v, v)
        return None

    def laden(self, a):
        return Artikel(a.titel, a.pfad, self.eintraege[a.titel], f"https://de.wiktionary.org/wiki/{a.titel}")


def test_deutscher_teil_und_aufraeumen():
    teil = woerterbuch.deutscher_teil(BANK)
    assert "englische Bedeutung" not in teil and "Siehe auch" not in teil
    text, namen = woerterbuch.aufraeumen(teil)
    assert namen == ["Worttrennung", "Bedeutungen", "Herkunft", "Beispiele", "Redewendungen", "Worttrennung",
                     "Bedeutungen"]
    assert "IPA" not in text and "Hörbeispiele" not in text and "Duden" not in text and "Kluge" not in text
    assert "Drittes Beispiel" not in text and "…" in text                       # Beispiele gekürzt
    assert "Substantiv, f, Bänke" in text and "\n\nSubstantiv, f, Banken" in text   # beide Wortarten
    assert "Geldinstitut" in text and "lange Bank schieben" in text


def test_eintrag_klein_geschrieben_findet_das_deutsche_wort():
    zim = Zim({"bank": ENGLISCH, "Bank": BANK})
    e = woerterbuch.eintrag(zim, "bank")
    assert e.titel == "Bank" and e.hat_bedeutungen and e.url.endswith("/Bank")
    assert woerterbuch.eintrag(zim, "Flubberwackel") is None
    assert woerterbuch.eintrag(Zim({"bank": ENGLISCH}), "bank") is None          # kein deutscher Teil


def test_flexionsform_bringt_die_grundform():
    e = woerterbuch.eintrag(Zim({"ging": GING, "gehen": GEHEN}), "ging")
    assert e.grundform == "gehen" and "zu Fuß fortbewegen" in e.text and e.hat_bedeutungen
    assert "Gong" not in e.text


def test_befehl_dict_und_stufe():
    k = config_modul.Config()
    z = Zustand(frage="/dict! Schadenfreude")
    assert not asyncio.run(befehle.erledigt(z, None, k))
    assert z.woerterbuch_befehl and z.frage == "Schadenfreude" and not z.nachschlagen
    z = Zustand(frage="/dict!")
    assert asyncio.run(befehle.erledigt(z, None, k)) and "/dict!" in z.antwort

    class Lex:
        woerterbuch = Zim({"Bank": BANK})

    z = Zustand(frage="Bank", woerterbuch_befehl=True)
    asyncio.run(stufe.ausfuehren(z, Lex(), k))
    assert z.woerterbuch["titel"] == "Bank" and z.woerterbuch["modus"] == "explizit"
    text = kontext.bauen(z)
    assert "Wörterbuch: Wiktionary, Eintrag „Bank“ (Hauptquelle" in text and "EIGENEN Worten" in text
    assert any(zeile.startswith("Quelle: Wiktionary") for zeile, _ in senden.signatur(z))

    z = Zustand(frage="Was heißt Flubberwackel?", woerterbuch_befehl=True)
    z.analyse = Analyse(wort="Flubberwackel")
    asyncio.run(stufe.ausfuehren(z, Lex(), k))
    assert "keinen Eintrag" in kontext.bauen(z)


def test_hintergrund_nur_mit_wort_und_ohne_werkzeug():
    k = config_modul.Config()

    class Lex:
        woerterbuch = Zim({"Bank": BANK})

    z = Zustand(frage="Woher kommt das Wort Bank?")
    z.analyse = Analyse(typ="faktenfrage", wort="Bank")
    asyncio.run(stufe.ausfuehren(z, Lex(), k))
    assert z.woerterbuch["modus"] == "hintergrund" and "(ergänzend)" in kontext.bauen(z)
    z = Zustand(frage="Wie viele Einwohner hat Köln?")
    z.analyse = Analyse(typ="faktenfrage")
    asyncio.run(stufe.ausfuehren(z, Lex(), k))
    assert z.woerterbuch is None and not z.schritte
    z = Zustand(frage="Bank?")
    z.analyse = Analyse(typ="faktenfrage", wort="Flubber")
    asyncio.run(stufe.ausfuehren(z, Lex(), k))                                   # kein Eintrag: still
    assert z.woerterbuch["text"] == "" and "Wörterbuch" not in kontext.bauen(z)
    z = Zustand(frage="Woher kommt das Wort Bank?")
    z.analyse = Analyse(typ="faktenfrage", wort="Bank")
    asyncio.run(stufe.ausfuehren(z, None, k))                                    # kein Lexikon
    assert z.woerterbuch is None
