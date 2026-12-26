"""Prüfwerkzeug für eigene Bücher: Dateien lesen, suchen, messen."""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

from kassandra.wiki.abschnitte import Zerleger
from test_wiki import Embedding, Reranker, WortTokenizer

_spec = importlib.util.spec_from_file_location("buch_fragen", Path(__file__).parent.parent / "pruefstand" / "buch_fragen.py")
bf = importlib.util.module_from_spec(_spec)
sys.modules["buch_fragen"] = bf
_spec.loader.exec_module(bf)


def _buch(ordner):
    kopf = "# Mein Buch\n## Untertitel\n\n### Teil 1\n"
    (ordner / "000-Copyright.md").write_text(kopf + "Alle Rechte.", encoding="utf-8")
    (ordner / "101-Jagd.md").write_text(kopf + "#### Die Jagd\nTiere jagen ihre Beute im Wald.\n\n#### Innen\nMehr dazu.", encoding="utf-8")
    (ordner / "102-Musik.md").write_text(kopf + "#### Musik\nEine Band spielt laute Musik am Abend.", encoding="utf-8")
    (ordner / "103-Leer.md").write_text(kopf, encoding="utf-8")
    return bf.buch_laden(ordner, Zerleger(WortTokenizer(), 50, 0.0))


def test_buch_laden(tmp_path):
    stellen = _buch(tmp_path)
    assert [s.datei for s in stellen] == ["101-Jagd.md", "102-Musik.md"]
    assert stellen[0].titel == "Die Jagd" and stellen[0].quelle == "Mein Buch / Untertitel / Teil 1 / Die Jagd"
    assert "Mein Buch" not in stellen[0].text and "Innen" in stellen[0].text


async def test_suchen_messen_antworten(tmp_path, capsys):
    stellen, emb, rer = _buch(tmp_path), Embedding(), Reranker()
    v = await bf.einbetten(emb, [s.text for s in stellen])
    beste, nach_e = await bf.suchen("Welche Band spielt Musik?", stellen, v, emb, rer)
    assert stellen[beste[0][0]].datei == "102-Musik.md" and nach_e[0] == 1
    liste = tmp_path / "fragen.txt"
    liste.write_text("# Kommentar\nWelche Band spielt Musik? ;; 102\nWo steht das Geld? ;; -\nWelche Musik? ;; ?\nWas? ;; 999\n", encoding="utf-8")
    await bf.messen(bf.fragen_lesen(liste), stellen, v, emb, rer)
    aus = capsys.readouterr().out
    assert "1 von 2 Fragen" in aus and "→ 102-Musik.md" in aus and "gehört nicht ins Buch" in aus and "nichts mit „999“" in aus

    await bf.mitlesen(["Welche Band spielt Musik?", "Wie geht es dir heute?"], stellen, v, emb, rer)
    aus = capsys.readouterr().out
    assert "2 Fragen" in aus and "ab 0.5 :    1 Fragen (50.0 %)" in aus

    class Modell:
        async def chat(self, nachrichten, **_):
            return SimpleNamespace(text=nachrichten[-1]["content"])
    assert "laute Musik" in await bf.antworten("Welche Band?", beste, stellen, Modell())


def test_epub(tmp_path):
    import zipfile
    seite = "<html><head><title>x</title></head><body>{}</body></html>"
    with zipfile.ZipFile(tmp_path / "Buch.epub", "w") as z:
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/b.opf"/></rootfiles></container>')
        z.writestr("OEBPS/b.opf", '<package><manifest><item id="a" href="a%201.xhtml"/><item id="b" href="b.xhtml"/><item id="n" '
                   'href="n.xhtml" properties="nav"/></manifest><spine><itemref idref="n"/><itemref idref="b"/><itemref idref="a"/></spine></package>')
        z.writestr("OEBPS/n.xhtml", seite.format("<h1>Navigation</h1><p>weg</p>"))
        z.writestr("OEBPS/b.xhtml", seite.format("<h1>1 Suche</h1><p>Vorwort zur Suche.</p><h2>1.1 Bäume</h2><ul><li><p>Ein Punkt</p></li></ul>"
                                                 "<pre>a = 1\n  b = 2</pre><p>Kopie abcd-ef12-gh34-ij56 für Max</p>"))
        z.writestr("OEBPS/a 1.xhtml", seite.format("<h2>1.2 Graphen</h2><p>Knoten und Kanten.</p><h1>Impressum</h1><p>Verlag</p>"))
    teile = bf.epub_lesen(tmp_path / "Buch.epub")
    assert teile == [(["1 Suche"], "Vorwort zur Suche."), (["1 Suche", "1.1 Bäume"], "- Ein Punkt\n\na = 1\n  b = 2"),
                     (["1 Suche", "1.2 Graphen"], "Knoten und Kanten.")]
    stellen = bf.buch_laden(tmp_path, Zerleger(WortTokenizer(), 50, 0.0))
    assert stellen[1].quelle == "1 Suche / 1.1 Bäume" and stellen[1].titel == "1.1 Bäume"
    (tmp_path / "implizit").mkdir()
    (tmp_path / "implizit" / "Buch.epub").symlink_to(tmp_path / "Buch.epub")
    assert len(bf.buch_laden(tmp_path, Zerleger(WortTokenizer(), 50, 0.0))) == 3
