"""Anrede mit Namen: verschwindet aus Kassandras früheren Antworten, der Nutzer behält seinen Namen."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from kassandra import config
from kassandra.memory import anrede, gespraechsstand
from kassandra.memory.datenbank import Datenbank
from kassandra.zustand import Turn, Zustand

T0 = datetime(2027, 2, 7, 12, 0)


@pytest.mark.parametrize("vorher, nachher", [
    ("Jonas, für warme Hände hilft Wolle.", "Für warme Hände hilft Wolle."),
    ("Das freut mich, Jonas. Melde dich gern.", "Das freut mich. Melde dich gern."),
    ("Guten Morgen Jonas, schön, dass du da bist.", "Guten Morgen, schön, dass du da bist."),
    ("Das klingt gut, Jonas — viel Erfolg!", "Das klingt gut — viel Erfolg!"),
    ("Das freut mich, Jonas, dass es klappt.", "Das freut mich, dass es klappt."),
    ("Stimmt. Jonas, probier es aus.", "Stimmt. Probier es aus."),
    ("Dein Name ist Jonas.", "Dein Name ist Jonas."),                                   # keine Anrede
    ("Dazu passen Petra, Jonas und Martin.", "Dazu passen Petra, Jonas und Martin."),
])
def test_nur_die_anrede(vorher, nachher):
    assert anrede.ohne(vorher, {"Jonas"}) == nachher


@pytest.mark.parametrize("frage, namen", [
    ("Guten Morgen, ich bin Martin. Wer bist du?", {"Martin"}), ("Hi, ich heiße Anna-Lena und …", {"Anna-Lena"}),
    ("Mein Name ist Petra.", {"Petra"}), ("Ich bin müde.", set()), ("Martin kommt heute.", set()),
])
def test_vorstellung(frage, namen):
    assert anrede.namen([Turn(zeit=T0, frage=frage, antwort="")]) == namen


def test_verlauf_ohne_anrede_datenbank_unveraendert():
    with Datenbank(":memory:") as db:
        for i, frage in enumerate(["Hallo, ich bin Jonas.", "Schönes Wetter.", "Ich fahre Rad.", "Gegenwind!", "Uff."]):
            db.turn_speichern("g", Turn(zeit=T0 - timedelta(minutes=10 - i), frage=frage, antwort="Das klingt gut, Jonas."))
        z = Zustand(frage="Und jetzt?", gespraech="g", zeit=T0)
        gespraechsstand.laden(z, db, config.MemoryConfig())
        assert [t.antwort for t in z.letzte_turns] == ["Das klingt gut."] * 3
        assert "ich bin Jonas" in z.kurzfassung and z.kurzfassung.count("Jonas") == 1
        assert "Jonas" not in z.gespraechsstand.letzte_antwort
        assert db.letzte_turns("g", T0, 1, 60)[0].antwort == "Das klingt gut, Jonas."
