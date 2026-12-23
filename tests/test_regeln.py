"""Türsteher: Verzeichnis (regeln.toml) und Code müssen übereinstimmen, Prompts bleiben unter ihrer Obergrenze."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from kassandra import config, regeln
from kassandra.pipeline import kontext
from kassandra.zustand import Analyse, WerkzeugErgebnis, Zustand

WURZEL = Path(__file__).parent.parent
QUELLEN = {p: p.read_text(encoding="utf-8") for p in (WURZEL / "kassandra").rglob("[!.]*.py")}   # ohne „._…“ von macOS
CODE = "\n".join(QUELLEN.values())


def _namen(art: str) -> set[str]:
    return {n for n, r in regeln.verzeichnis().items() if r["art"] == art}


def test_eintraege_vollstaendig():
    for name, r in regeln.verzeichnis().items():
        assert set(r) == {"art", "tut", "warum", "beleg", "schalter"}, name
        assert r["art"] in regeln.ARTEN and r["tut"].strip() and r["warum"].strip(), name


def test_eingriffe_stehen_im_verzeichnis():
    im_code = set(re.findall(r'\.eingriff\(\s*"([\w.]+)"', CODE))
    assert im_code == _namen("eingriff"), "in regeln.toml eintragen oder dort streichen"


def test_material_regeln_stehen_im_verzeichnis():
    im_code = set(re.findall(r"# Regel: ([\w.]+\w)", CODE))
    assert im_code == _namen("material"), "in regeln.toml eintragen oder dort streichen"


def test_prompt_regeln_haben_datei_und_werden_benutzt():
    dateien = {p.stem for p in (WURZEL / "prompts" / "regeln").glob("[!.]*.md")}
    assert dateien == _namen("prompt")
    quelle = QUELLEN[WURZEL / "kassandra" / "pipeline" / "kontext.py"]
    assert not {n for n in dateien if f'"{n}"' not in quelle}, "Regel ohne Verwendung"


def test_schalter_wirken():
    for name in regeln.abschaltbar() - _namen("prompt"):
        assert f'"{name}")' in CODE, f"{name}: regeln.aktiv(config, …) fehlt im Code"


def test_belege_gibt_es():
    katalog = "\n".join(p.read_text(encoding="utf-8") for p in (WURZEL / "pruefstand" / "fragen").glob("[!.]*.md"))
    fragen = set(re.findall(r"^([A-Z]+\d+)\. ", katalog, re.M))
    for name, r in regeln.verzeichnis().items():
        assert set(r["beleg"]) <= fragen, name


def test_prompts_unter_der_obergrenze():
    for name, n in regeln.woerter().items():
        assert n <= regeln.GRENZEN[name], f"{name}: {n} Wörter. Erst etwas streichen, dann ergänzen."


def test_keine_geschichte_im_code():
    """Messungen und Herkunft gehören nach docs/ und regeln.toml (Grundsatz 8)."""
    muster = re.compile(r"\bPatch \d|[Üü]bernommen aus|[Gg]emessen (?:am )?\d|Messung \d|\(\d\d\.\d\d\.20\d\d\)")
    treffer = [f"{p.name}: {m.group()}" for p, text in QUELLEN.items() for m in muster.finditer(text)]
    assert not treffer


def test_regel_abschalten_und_mitschreiben():
    z = Zustand(frage="Wie wird es?", zeit=datetime(2026, 12, 22), analyse=Analyse(typ="faktenfrage"),
                werkzeuge=[WerkzeugErgebnis("weather", text="sonnig")])
    voll = kontext.bauen(z)
    assert z.regeln == ["basis", "wetter"]
    ohne = kontext.bauen(z, ohne=["wetter"])
    assert z.regeln == ["basis"] and len(ohne) < len(voll) and "sonnig" in ohne


def test_config_lehnt_unbekannte_regeln_ab(tmp_path):
    vorlage = (WURZEL / "kassandra.beispiel.toml").read_text(encoding="utf-8")
    assert vorlage.split("\n[")[-1].startswith("regeln]")          # letzter Abschnitt der Vorlage
    datei = tmp_path / "kassandra.toml"
    datei.write_text(vorlage + 'aus = ["kalender.neben_der_schicht"]\n', encoding="utf-8")
    assert not regeln.aktiv(config.lade(datei, mail_pruefen=False), "kalender.neben_der_schicht")
    datei.write_text(vorlage + 'aus = ["gibt.es.nicht"]\n', encoding="utf-8")
    with pytest.raises(config.ConfigFehler, match="gibt.es.nicht"):
        config.lade(datei, mail_pruefen=False)


def test_zaehlen(tmp_path):
    ordner = tmp_path / "2026-12"
    ordner.mkdir()
    (ordner / "a.json").write_text(json.dumps({"eingriffe": [{"regel": "werkzeuge.korrekturrunde"}] * 2,
                                               "regeln": ["basis"]}), encoding="utf-8")
    (ordner / "b.json").write_text("kaputt", encoding="utf-8")
    zaehler, mails = regeln.zaehlen(tmp_path, 30)
    assert mails == 1 and zaehler == {"werkzeuge.korrekturrunde": 1, "basis": 1}      # je Mail einmal
