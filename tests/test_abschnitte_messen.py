"""Messskript für die Abschnittsgröße: Auszug füllen, Nachbarn, Überschriften, Fragenliste."""
import importlib.util
import re
from pathlib import Path
from types import SimpleNamespace

from kassandra.wiki.abschnitte import Zerleger
from test_wiki import Reranker, WortTokenizer

ORDNER = Path(__file__).parent.parent / "pruefstand"
_spec = importlib.util.spec_from_file_location("abschnitte_messen", ORDNER / "abschnitte_messen.py")
am = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(am)


def test_fragenliste_ist_lesbar():
    liste = am.fragen_lesen(ORDNER / "treffer.txt")
    assert len(liste) >= 35 and all(f.endswith("?") and t for f, t, _ in liste)


def test_auszug_haelt_den_platz_ein_und_verbindet_nachbarn():
    text = "aa aa bb bb cc cc dd dd"
    orte = am.stellen(text, ["aa aa", "bb bb", "cc cc", "dd dd"])
    zaehlen = lambda t: len(t.split())                                                                      # noqa: E731
    assert [text[a:b] for a, b in am.auszug(text, orte, [3, 0, 1], 4, False, zaehlen)] == ["aa aa", "dd dd"]
    assert [text[a:b] for a, b in am.auszug(text, orte, [1, 3], 6, True, zaehlen)] == ["aa aa bb bb cc cc"]
    assert am.auszug(text, orte, [1], 1, False, zaehlen) == []


def test_ueberschrift():
    text = "Einleitung hier.\n\nVermessung\n\nDort erreichte er 2713 Meter."
    assert am.ueberschrift(text, text.index("Dort")) == "Vermessung" and am.ueberschrift(text, 3) == ""


async def test_messen_laeuft_durch(capsys):
    text = "Der Wal ist groß. Er lebt im Meer.\n\nTauchen\n\n" + "Er frisst Krill und Fisch. " * 40 + "Er taucht tausend Meter tief."
    aufgabe = ("Wie tief taucht er?", SimpleNamespace(titel="Wal", text=text), re.compile("tausend Meter"))
    await am.messen([aufgabe], Reranker(), lambda g, u: Zerleger(WortTokenizer(), g, u), [20, 60], einzeln=True)
    aus = capsys.readouterr().out
    assert aus.count("|") > 20 and "100%" in aus and "fehlt bei 1500: nichts" in aus


def test_aufgaben_laden_holt_den_text(tmp_path, capsys):
    """Wie die echte ZIM-Datei: titel() findet nur, erst laden() bringt den Text."""
    from kassandra.wiki.zim import Artikel
    texte = {"Wal": "Der Wal ist ein sehr großes Säugetier und lebt im Meer, nicht an Land.\n\nEr taucht tausend Meter tief."}

    class Zim:
        def titel(self, t):
            return Artikel(t, t) if t in texte else None

        def laden(self, a):
            return Artikel(a.titel, a.pfad, texte[a.pfad])
    liste = tmp_path / "t.txt"
    liste.write_text("Wie tief? ;; Wal ;; tausend\nWas? ;; Wal ;; Säugetier\nWo? ;; Wal ;; Mond\nWer? ;; Hai ;; x\n", encoding="utf-8")
    assert [a[0] for a in am.aufgaben_laden(Zim(), liste)] == ["Wie tief?"]
    aus = capsys.readouterr().out
    assert "schon in der Einleitung" in aus and "nicht im Artikel" in aus and "Artikel fehlt" in aus
