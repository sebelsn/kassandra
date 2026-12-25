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
    liste.write_text("# Kommentar\nWelche Band spielt Musik? ;; 102\nWo steht das Geld? ;; -\nWas? ;; 999\n", encoding="utf-8")
    await bf.messen(bf.fragen_lesen(liste), stellen, v, emb, rer)
    aus = capsys.readouterr().out
    assert "1 von 2 Fragen" in aus and "nicht im Buch" in aus and "keine Datei mit „999“" in aus

    class Modell:
        async def chat(self, nachrichten, **_):
            return SimpleNamespace(text=nachrichten[-1]["content"])
    assert "laute Musik" in await bf.antworten("Welche Band?", beste, stellen, Modell())
