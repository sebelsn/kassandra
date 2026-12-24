"""Messskript Reranker gegen Reranker plus Embedding."""
import base64
import importlib.util
import re
from pathlib import Path

import numpy as np

from kassandra.wiki.abschnitte import Zerleger
from kassandra.wiki.zim import Artikel
from test_wiki import URANUS, Embedding, Reranker, WortTokenizer, Zim

_spec = importlib.util.spec_from_file_location("embedding_messen", Path(__file__).parent.parent / "pruefstand" / "embedding_messen.py")
em = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(em)


class Dienst:
    async def post(self, pfad, daten):
        v = await Embedding().dicht(daten["input"])
        return {"data": [{"index": i, "embedding": base64.b64encode(np.asarray(z, np.float32).tobytes()).decode()}
                         for i, z in enumerate(v)][::-1]}


def test_reihen():
    r, e = np.array([0.9, 0.8, 0.1, 0.2] + [0.0] * 8), np.array([0.0, 0.9, 0.8, 0.7] + [0.5] * 8)
    aus = em.reihen(r, e)
    assert aus["Reranker"][0] == 0 and aus["Embedding"][0] == 1
    assert 0 not in aus["Veto"] and aus["Veto"][0] == 1 and aus["Mischung"][0] == 1
    assert len(aus["Vorauswahl 40"]) == 12


def test_frage_mit_thema():
    assert em.frage_mit_thema("Wie tief taucht er?", "Pottwal") == "Pottwal: Wie tief taucht er?"
    assert em.frage_mit_thema("Wie tief tauchen Pottwale?", "Pottwal") == "Wie tief tauchen Pottwale?"


async def test_vektoren_in_der_richtigen_reihenfolge():
    v = await em.Vektoren(Dienst(), "m").holen(["jagd", "musik"])
    assert v.shape[0] == 2 and v[0][0] > 0.9 and v[1][0] == 0


async def test_messen_laeuft_durch(capsys):
    zim = Zim(URANUS, {"Monde": ["Portia", "Honda"]})
    frage = "Wieviele Monde Uranus erste entdeckte?"
    artikel = await em.artikel_dazu(frage, zim.laden(Artikel("Uranus", "Uranus")), zim, Reranker(), 3)
    assert [a.titel for a in artikel] == ["Uranus", "Portia", "Honda"]
    await em.messen([(frage, re.compile("29"), artikel)], Reranker(), em.Vektoren(Dienst(), "m"),
                    Zerleger(WortTokenizer(), 20, 0.0), einzeln=True)
    aus = capsys.readouterr().out
    assert "Vorauswahl 40" in aus and "1 von 1" in aus and "Ausreißer" in aus
