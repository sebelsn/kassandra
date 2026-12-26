"""Zitate: aus der Wikiquote sammeln, eines je Woche unter die Wochenmail."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from kassandra import config, zitate

MONTAG = date(2027, 2, 8)


@pytest.fixture
def k(tmp_path):
    k = config.Config()
    k.dienst.datenordner = str(tmp_path)
    return k


def test_jede_woche_ein_anderes(k):
    assert zitate.der_woche(k, MONTAG) == ""                                      # keine Datei, kein Zitat
    zitate.datei(k).write_text("# Kopf\n\nEins // zwei | Anna Beispiel | Werk, 1920\nDrei | Bert Muster\nkaputt\n"
                               "Vier | Bert Muster | Heft 2\n", encoding="utf-8")
    drei = [zitate.der_woche(k, MONTAG + timedelta(days=7 * i)) for i in range(3)]
    assert set(drei) == {"„Eins\nzwei“\n– Anna Beispiel, Werk, 1920", "„Drei“\n– Bert Muster", "„Vier“\n– Bert Muster, Heft 2"}
    assert zitate.der_woche(k, MONTAG + timedelta(days=21)) == drei[0]             # erst dann von vorn


@pytest.mark.parametrize("roh, kurz", [
    ("Gesamtausgabe Ton, 2002, CD 7 ISBN 3-00-000000-0", "Gesamtausgabe Ton, 2002, CD 7"),
    ("Tagebücher, 4. Juli 1916. In: Tagebücher 1910-1923, Hrsg. Muster", "Tagebücher, 4. Juli 1916"),
    ("In: Die Zeitung, 1920", "Die Zeitung, 1920"),
    ("Hrsg. Max Muster, 1990, Bd. 2 ISBN 3-00-000000-0", "Max Muster, 1990, Bd. 2"),
    ("Das Heft, Seite 445 books.google", "Das Heft, Seite 445"),
])
def test_quelle_kuerzen(roh, kurz):
    assert zitate._quelle(roh) == kurz


def test_sammeln(tmp_path):
    writer = pytest.importorskip("libzim.writer")

    class Seite(writer.Item):
        def __init__(self, titel, inhalt):
            super().__init__()
            self.titel, self.inhalt = titel, inhalt

        def get_path(self):
            return self.titel.replace(" ", "_")

        def get_title(self):
            return self.titel

        def get_mimetype(self):
            return "text/html"

        def get_contentprovider(self):
            return writer.StringProvider(f"<html><body>{self.inhalt}</body></html>")

        def get_hints(self):
            return {writer.Hint.FRONT_ARTICLE: True}

    lang = "x" * (zitate.MAX_ZEICHEN + 1)
    with writer.Creator(str(tmp_path / "q.zim")) as c:
        c.set_mainpath("Geduld")
        c.add_item(Seite("Anna Beispiel", '<h2>Überprüft</h2><ul><li>"Eigenes." - Werk, S. 1</li><li>"Ohne Quelle."</li></ul>'
                         '<h2>Fälschlich zugeschrieben</h2><ul><li>"Nie gesagt." - Kalender</li></ul>'))
        c.add_item(Seite("Geduld", '<h2>Zitate</h2><ul><li>"Vom <a href="T">Thema</a>." - <i><a href="A">Anna Beispiel</a>, Heft 2</i></li>'
                         f'<li>"Fremdes." - Carl Fremd, Buch</li><li>"{lang}" - Anna Beispiel, Buch</li></ul>'))
    assert zitate.sammeln(tmp_path / "q.zim", ["Anna Beispiel"]) == [
        ["Eigenes.", "Anna Beispiel", "Werk, S. 1"], ["Vom Thema.", "Anna Beispiel", "Heft 2"]]
