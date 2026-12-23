import json
from datetime import datetime
from pathlib import Path

import pytest

from kassandra import config, prompts
from kassandra.modell.sprachmodell import Antwort
from kassandra.modell.verbindung import DienstFehler
from kassandra.pipeline import analyse
from kassandra.pruefstand import fragen
BEKANNT = ["date_diff", "date_info", "date_next_weekday", "date_week_range", "execute_python",
           "convert_unit", "vector_distance", "astro", "weather", "calendar_get"]
from kassandra.zustand import Gespraechsstand, Zustand

WURZEL = Path(__file__).resolve().parent.parent


class ModellStub:
    """Gibt eine vorgegebene Antwort zurück und merkt sich die Anfrage."""

    def __init__(self, text="", fehler=None, ende="stop"):
        self.text, self.fehler, self.ende, self.anfrage = text, fehler, ende, None

    async def chat(self, nachrichten, **kw):
        self.anfrage = {"nachrichten": nachrichten, **kw}
        if self.fehler:
            raise self.fehler
        return Antwort(text=self.text, ende=self.ende, dauer_s=0.5, tokens_prompt=100, tokens_antwort=20)


def _antwort(**ueber):
    d = {"thema": "Weihnachten", "absicht": "Tage zählen", "begriffe": ["Weihnachten"], "gegeben": "heute",
         "gesucht": "Anzahl Tage", "typ": "berechnung", "tools": ["date_diff"], "unklar": "nichts"}
    d.update(ueber)
    return json.dumps(d)


def test_prompt_ohne_offene_platzhalter():
    text = prompts.lade("analyse", werkzeuge="a, b", max_tools=2)
    assert "{{" not in text and "<!--" not in text and "höchstens 2" in text
    with pytest.raises(KeyError):
        prompts.lade("analyse", werkzeuge="a")


def test_hinweis():
    z = Zustand(frage="Und in Meilen?", vorherige_fragen=["eins", "zwei", "drei"],
                gespraechsstand=Gespraechsstand(thema="Distanz", letzte_tools=["convert_unit"], letzter_wert="42 km"))
    h = analyse.hinweis(z)
    assert h == ('[Vorheriges Thema: Distanz | zuletzt genutztes Tool: convert_unit | letztes Ergebnis: 42 km | '
                 'Vorherige Fragen: "zwei" / "drei"]')
    assert analyse.hinweis(Zustand(frage="x")) == ""


async def test_erfolgreiche_analyse():
    k = config.Config()
    z = Zustand(frage="Wie viele Tage bis Weihnachten?", zeit=datetime(2026, 12, 20, 17, 30))
    m = ModellStub(_antwort())
    await analyse.ausfuehren(z, m, k, BEKANNT)
    assert z.analyse.typ == "berechnung" and z.analyse.tools == ["date_diff"]
    assert z.eingriffe == [] and z.fehler == []
    nutzer = m.anfrage["nachrichten"][1]["content"]
    assert nutzer.startswith("[Systemzeit: Sonntag, 20. Dezember 2026, 17:30 Uhr")
    assert m.anfrage["temperatur"] == 0.0 and m.anfrage["denken"] is None
    assert m.anfrage["wiederholungsstrafe"] is None
    assert m.anfrage["json_schema"]["properties"]["tools"]["maxItems"] == 2


async def test_denken_nur_wenn_eingestellt():
    k = config.Config()
    k.analyse.denken = "low"
    m = ModellStub(_antwort())
    await analyse.ausfuehren(Zustand(frage="x"), m, k, BEKANNT)
    assert m.anfrage["denken"] == "low"


async def test_eingriffe_werden_protokolliert():
    k = config.Config()
    k.pipeline.max_tools = 1
    z = Zustand(frage="x")
    await analyse.ausfuehren(z, ModellStub(_antwort(tools=["weather", "erfunden", "weather", "astro"], typ="quatsch")),
                             k, BEKANNT)
    assert z.analyse.tools == ["weather"] and z.analyse.typ == "frage"
    assert [e.regel for e in z.eingriffe] == ["analyse.unbekannte_tools", "analyse.zu_viele_tools",
                                              "analyse.unbekannter_typ"]


async def test_fehler_bleiben_im_schritt():
    k = config.Config()
    z = Zustand(frage="x")
    await analyse.ausfuehren(z, ModellStub(fehler=DienstFehler("Sprachmodell", "weg")), k, BEKANNT)
    assert z.analyse is None and z.fehler == ["analyse: weg"]
    z = Zustand(frage="x")
    await analyse.ausfuehren(z, ModellStub('{"thema": "abgeschn', ende="length"), k, BEKANNT)
    assert z.analyse is None and "abgeschnitten" in z.fehler[0]


def test_zustand_als_json(tmp_path):
    z = Zustand(frage="x", zeit=datetime(2026, 12, 20, 17, 30))
    z.eingriff("test.regel", "a", "b")
    z.speichern(tmp_path / "z.json")
    d = json.loads((tmp_path / "z.json").read_text())
    assert d["zeit"] == "2026-12-20T17:30:00" and d["eingriffe"][0]["regel"] == "test.regel"


def test_fragenkataloge():
    b = fragen.lies(WURZEL / "pruefstand/fragen/benchmark.md")
    assert len(b) == 80 and b[0].id == "B1001" and b[0].abschnitt == "1"
    ketten = [f for f in b if f.kette == "BK21"]
    assert len(ketten) == 3
    assert len(fragen.lies(WURZEL / "pruefstand/fragen/anschluss.md")) == 24
    assert len(fragen.lies(WURZEL / "pruefstand/fragen/pool.md")) == 1577
    assert [f.id for f in fragen.auswaehlen(b, nur="B1002,B1001")] == ["B1001", "B1002"]
    assert all(f.abschnitt == "8" for f in fragen.auswaehlen(b, abschnitte="8"))
