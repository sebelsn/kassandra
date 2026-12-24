"""Gespräch im Terminal: zwei Fragen, Aufzeichnung mit Verlauf."""
import json
import os
import subprocess
import sys

from test_pruefen import WURZEL, _dienste_im_hintergrund


def test_zwei_fragen_und_aufzeichnung(ordner, config_datei):
    _dienste_im_hintergrund(ordner)
    ziel = ordner / "g.jsonl"
    r = subprocess.run([sys.executable, "pruefstand/gespraech.py", "--config", str(config_datei()), "--ziel", str(ziel)],
                       input="Wie viele Tage bis Weihnachten?\nUnd bis Ostern?\n\n", capture_output=True, text=True, cwd=WURZEL,
                       timeout=60, env={**os.environ, "XDG_DATA_HOME": str(ordner / "share"), "PYTHONPATH": str(WURZEL)})
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("Kassandra (") == 2 and "analyse" in r.stdout
    zeilen = [json.loads(z) for z in ziel.read_text(encoding="utf-8").splitlines()]
    assert [z["kennung"] for z in zeilen] == ["T1", "T2"]
    assert len(zeilen[1]["letzte_turns"]) == 1                                   # die zweite Frage kennt die erste
    assert any(v["stufe"] == "antwort" and v["beginn_ms"] >= 0 for v in zeilen[0]["verlauf"])
    assert not (ordner / "share" / "kassandra" / "kassandra.db").exists()        # echtes Gedächtnis unberührt
