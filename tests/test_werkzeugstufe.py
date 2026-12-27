from datetime import datetime

from kassandra import config
from kassandra.modell.sprachmodell import Antwort, ToolAufruf
from kassandra.modell.verbindung import DienstFehler
from kassandra.pipeline import werkzeugstufe
from kassandra.zustand import Analyse, Zustand


class Drehbuch:
    """Modell-Ersatz, der pro Runde eine vorgegebene Antwort liefert und alle Anfragen mitschreibt."""

    def __init__(self, *runden):
        self.runden, self.anfragen = list(runden), []

    async def chat(self, nachrichten, **kw):
        self.anfragen.append({"nachrichten": [dict(n) for n in nachrichten], **kw})
        r = self.runden.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _aufruf(name, **args):
    return Antwort(tool_aufrufe=[ToolAufruf(name, args, f"id-{name}")], dauer_s=0.2, tokens_prompt=50, tokens_antwort=10)


def _zustand(*tools, gegeben="keine", gesucht="Ergebnis"):
    return Zustand(frage="Testfrage", zeit=datetime(2026, 12, 20, 17, 30),
                   analyse=Analyse(typ="berechnung", tools=list(tools), gegeben=gegeben, gesucht=gesucht))


async def test_ein_tool_eine_runde():
    z = _zustand("date_diff", gegeben="heute", gesucht="Tage bis Weihnachten")
    m = Drehbuch(_aufruf("date_diff", date1="2026-12-24", date2=None))
    await werkzeugstufe.ausfuehren(z, m, config.Config())
    assert len(m.anfragen) == 1 and m.anfragen[0]["tool_choice"] == "required"
    assert [t["function"]["name"] for t in m.anfragen[0]["tools"]] == ["date_diff"]
    nutzer = m.anfragen[0]["nachrichten"][1]["content"]
    assert "[Bereits erkannt, was gesucht wird: Tage bis Weihnachten]" in nutzer
    assert "gegebene Werte" not in nutzer                 # stehen in der Frage; die Analyse ergänzte dort falsche Jahre
    assert z.werkzeuge[0].wert == 4 and z.eingriffe == [] and z.fehler == []


async def test_korrekturrunde_nach_fehler():
    z = _zustand("execute_python")
    m = Drehbuch(_aufruf("execute_python", code="answer = ("), _aufruf("execute_python", code="answer = 2 + 2"))
    await werkzeugstufe.ausfuehren(z, m, config.Config())
    assert [w.ok for w in z.werkzeuge] == [False, True] and z.werkzeuge[1].wert == 4
    zweite = m.anfragen[1]
    assert zweite["tool_choice"] == "required"
    rollen = [n["role"] for n in zweite["nachrichten"]]
    assert rollen == ["system", "user", "assistant", "tool"]
    assert zweite["nachrichten"][3]["content"].startswith("Fehler: Syntaxfehler")
    assert [e.regel for e in z.eingriffe] == ["werkzeuge.korrekturrunde"]


async def test_zwei_tools_nacheinander():
    z = _zustand("date_info", "date_diff")
    m = Drehbuch(_aufruf("date_info", date="2027-01-01"), _aufruf("date_diff", date1="2027-01-01", date2=None))
    await werkzeugstufe.ausfuehren(z, m, config.Config())
    assert [w.name for w in z.werkzeuge] == ["date_info", "date_diff"]
    assert m.anfragen[1]["tool_choice"] == "auto"
    assert z.schritte[-1].tokens_prompt == 100 and z.schritte[-1].fenster == 60     # zwei Aufrufe, jeder mit eigenem Fenster


async def test_kein_aufruf_und_fremde_tools():
    z = _zustand("date_diff")
    await werkzeugstufe.ausfuehren(z, Drehbuch(Antwort(text="Das sind 4 Tage.")), config.Config())
    assert "kein Tool-Aufruf" in z.fehler[0]
    z = _zustand("date_diff")
    await werkzeugstufe.ausfuehren(z, Drehbuch(_aufruf("execute_python", code="answer = 1"), Antwort()), config.Config())
    assert z.werkzeuge == [] and z.eingriffe[0].regel == "werkzeuge.nicht_verlangt"


async def test_nicht_verfuegbar_und_dienstfehler():
    z = _zustand("weather_gibts_noch_nicht")
    await werkzeugstufe.ausfuehren(z, Drehbuch(), config.Config())
    assert z.eingriffe[0].regel == "werkzeuge.nicht_verfuegbar" and z.werkzeuge == []
    z = _zustand("date_info", "date_diff")
    m = Drehbuch(_aufruf("date_info", date=None), DienstFehler("Sprachmodell", "Zeitlimit"))
    await werkzeugstufe.ausfuehren(z, m, config.Config())
    assert len(z.werkzeuge) == 1 and z.fehler == ["werkzeuge: Zeitlimit"]


async def test_ohne_tools_nichts_tun():
    z = Zustand(frage="x", analyse=Analyse(typ="beschreibung"))
    await werkzeugstufe.ausfuehren(z, Drehbuch(), config.Config())
    assert z.schritte == []


async def _planen(monkeypatch, kalender: str, *wetter: tuple[str, str]):
    """Ein Kalenderaufruf und mehrere Wetteraufrufe in einer Runde; die Werkzeuge selbst sind nachgebaut."""
    from kassandra import werkzeuge as w
    from kassandra.zustand import WerkzeugErgebnis

    async def nachgebaut(name, argumente, kontext):
        return WerkzeugErgebnis(name=name, argumente=dict(argumente), text=f"{name} {argumente.get('zeitraum')}")
    monkeypatch.setattr(w, "ausfuehren", nachgebaut)
    z = _zustand("calendar_get", "weather")
    aufrufe = [ToolAufruf("calendar_get", {"zeitraum": kalender, "suche": "frei"}, "k")] + [
        ToolAufruf("weather", {"city": ort, "zeitraum": t}, f"w{i}") for i, (ort, t) in enumerate(wetter)]
    k = config.Config()
    k.werkzeuge.kalender = "/tmp"
    await werkzeugstufe.ausfuehren(z, Drehbuch(Antwort(tool_aufrufe=aufrufe, dauer_s=0.1, tokens_prompt=1, tokens_antwort=1)), k)
    return z


async def test_wetter_deckt_alle_tage_des_kalenders(monkeypatch):
    # heute = 20.12.: 14 Tage im Kalender, das Modell fragte nur zwei davon beim Wetter ab
    z = await _planen(monkeypatch, "nächste zwei Wochen", ("", "25.12.2026"), ("", "4.1.2027"))
    assert [(w.name, w.argumente["zeitraum"]) for w in z.werkzeuge] == [
        ("calendar_get", "nächste zwei Wochen"), ("weather", "20.12.2026 bis 04.01.2027")]
    assert [e.regel for e in z.eingriffe] == ["werkzeuge.wetter_ergaenzt"]
    z = await _planen(monkeypatch, "", ("", "morgen"))                   # „mein nächster freier Tag“
    assert z.werkzeuge[-1].argumente["zeitraum"] == "20.12.2026 bis 02.01.2027"


async def test_wetter_bleibt_wenn_es_reicht(monkeypatch):
    for kalender, wetter in (("Samstag", [("Rostock", "Samstag")]),                          # ein Tag
                             ("Wochenende", [("", "nächste 14 Tage")]),                      # schon abgedeckt
                             ("nächste Woche", [("Kiel", "Montag"), ("Jena", "Montag")]),    # Orte im Vergleich
                             ("Februar 2027", [("", "Februar 2027")])):                      # jenseits der Vorhersage
        z = await _planen(monkeypatch, kalender, *wetter)
        assert len(z.werkzeuge) == 1 + len(wetter) and not z.eingriffe, kalender
