"""Grammatikprüfung: Befunde, eindeutige harmlose Korrekturen, Fehler des Dienstes, Nachprüfen eines Laufs."""

import json
import subprocess
import sys

from kassandra import config
from kassandra.modell.languagetool import Treffer
from kassandra.modell.verbindung import DienstFehler
from kassandra.pipeline import grammatik
from kassandra.zustand import Zustand
from test_pruefen import WURZEL, _dienste_im_hintergrund

TEXT = "Ich habe einen Häuser gesehen. Siehe https://einen.Häuser.de und 3 Bäume. Das ist gut."


class _LT:
    def __init__(self, treffer=None, fehler=None):
        self.treffer, self.fehler = treffer or [], fehler

    async def pruefen(self, text):
        if self.fehler:
            raise self.fehler
        return self.treffer


def _t(stelle, vorschlaege, regel="DE_AGREEMENT", text=TEXT):
    i = text.find(stelle)
    return Treffer(regel=regel, start=i, laenge=len(stelle), text=stelle, vorschlaege=vorschlaege)


def _k(modus):
    k = config.Config()
    k.grammatik.modus = modus
    return k


async def test_protokollieren_aendert_nichts():
    z = Zustand(frage="?", antwort=TEXT)
    stil = _t("Das", ["Dies"], "DE_REPEATEDWORDS")
    stil.kategorie = "REPETITIONS_STYLE"
    await grammatik.ausfuehren(z, _LT([_t("einen Häuser", ["ein Haus"]), _t("Häuser", ["Haus"], "GERMAN_SPELLER_RULE"),
                                       stil]), _k("protokollieren"))
    assert z.antwort == TEXT and not z.eingriffe
    assert [b["regel"] for b in z.grammatik] == ["DE_AGREEMENT"]          # Rechtschreibung ignoriert


async def test_korrigieren_nur_eindeutig_und_harmlos():
    treffer = [_t("einen Häuser", ["einen Haus"]),                      # eindeutig, ähnlich → korrigiert
               _t("3 Bäume", ["drei Bäume"]),                            # Ziffer → nein
               _t("Das ist gut", ["Das ist schön", "Das wäre gut"]),     # zwei Vorschläge → nein
               _t("https://einen.Häuser.de", ["x"]),                     # URL → nein
               _t("Siehe", ["Sehe"], "ANDERE_REGEL")]                    # nicht in [grammatik] regeln → nein
    z = Zustand(frage="?", antwort=TEXT)
    await grammatik.ausfuehren(z, _LT(treffer), _k("korrigieren"))
    assert z.antwort == TEXT.replace("einen Häuser", "einen Haus", 1)
    assert [b["korrigiert"] for b in z.grammatik] == [True, False, False, False, False]
    assert z.eingriffe[0].regel == "grammatik.korrigiert" and z.eingriffe[0].nachher == "einen Haus"


async def test_dienst_weg_und_aus():
    z = Zustand(frage="?", antwort=TEXT)
    await grammatik.ausfuehren(z, _LT(fehler=DienstFehler("LanguageTool", "weg")), _k("korrigieren"))
    assert z.antwort == TEXT and z.fehler == ["grammatik: weg"]
    z = Zustand(frage="?", antwort=TEXT)
    await grammatik.ausfuehren(z, _LT([_t("einen Häuser", ["ein Haus"])]), _k("aus"))
    assert not z.schritte and not z.grammatik
    z = Zustand(frage="/fakten!", antwort=TEXT, befehl="fakten")
    await grammatik.ausfuehren(z, _LT([_t("einen Häuser", ["ein Haus"])]), _k("korrigieren"))
    assert not z.schritte


def test_befehl_grammatik_nachpruefen(ordner, config_datei):
    _dienste_im_hintergrund(ordner)
    lauf = ordner / "lauf.jsonl"
    lauf.write_text("\n".join(json.dumps({"kennung": k, "antwort": a}) for k, a in
                              [("B1", "Alles gut."), ("B2", "Ich habe einen Häuser gesehen.")]), encoding="utf-8")
    r = subprocess.run([sys.executable, "-m", "kassandra.start", "--config", str(config_datei()), "grammatik", str(lauf)],
                       capture_output=True, text=True, cwd=WURZEL, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "B2: DE_AGREEMENT (GRAMMAR) „einen Häuser“ → ein Haus" in r.stdout
    assert "2 Antworten geprüft, 1 mit Befund, 1 Befunde, davon 1 automatisch korrigierbar" in r.stdout
