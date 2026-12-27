"""kassandra pruefen gegen die Attrappen, in einem eigenen Prozess (wie von Hand aufgerufen)."""

import re
import asyncio
import subprocess
import sys
import threading
from pathlib import Path

from attrappen import llm_app, npu_app, starten

WURZEL = Path(__file__).resolve().parent.parent


def _dienste_im_hintergrund(ordner, **llm):
    bereit = threading.Event()
    schleife = asyncio.new_event_loop()

    async def los():
        await starten(llm_app(**llm), f"{ordner}/llm.sock")
        await starten(npu_app(), f"{ordner}/npu.sock")
        bereit.set()

    def lauf():
        asyncio.set_event_loop(schleife)
        schleife.run_until_complete(los())
        schleife.run_forever()

    threading.Thread(target=lauf, daemon=True).start()
    bereit.wait(10)


def _pruefen(datei):
    # Ohne Internet: die Ortssuche meldet nur eine Warnung, die Prüfung läuft weiter.
    return subprocess.run([sys.executable, "-m", "kassandra.start", "--config", str(datei), "pruefen", "--ohne-mail"],
                          capture_output=True, text=True, cwd=WURZEL, timeout=90)


def test_alles_in_ordnung(ordner, config_datei):
    _dienste_im_hintergrund(ordner)
    r = _pruefen(config_datei())
    print(r.stdout)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "JSON-Schema wird erzwungen" in r.stdout
    assert "Tool-Aufrufe funktionieren" in r.stdout
    assert "Denken lässt sich einschalten" in r.stdout
    assert "Werkzeuge" in r.stdout and re.search(r"Verfügbar: .*\bdate_diff\b", r.stdout)       # davor evtl. etf (yfinance)
    assert "Alles in Ordnung" in r.stdout


def test_server_ignoriert_schema_und_denken(ordner, config_datei):
    _dienste_im_hintergrund(ordner, denken_ignorieren=True, schema_ignorieren=True)
    r = _pruefen(config_datei())
    print(r.stdout)
    assert r.returncode == 1
    assert "JSON-Schema wird nicht erzwungen" in r.stdout
    assert "obwohl Denken aus war" in r.stdout


def test_dienste_fehlen(ordner, config_datei):
    r = _pruefen(config_datei())
    print(r.stdout)
    assert r.returncode == 1
    assert "kein Socket" in r.stdout


def test_kaputte_config(ordner, config_datei):
    r = _pruefen(config_datei("[mail]\nadresse = 1\n"))
    print(r.stdout)
    assert r.returncode == 1
    assert "Dienste wurden nicht geprüft" in r.stdout


def test_befehl_analyse(ordner, config_datei):
    _dienste_im_hintergrund(ordner)
    datei = config_datei()
    r = subprocess.run([sys.executable, "-m", "kassandra.start", "--config", str(datei), "analyse",
                        "Wie viele Tage bis Weihnachten?", "--vorher", "Hallo"],
                       capture_output=True, text=True, cwd=WURZEL, timeout=60,
                       env={**__import__("os").environ, "XDG_DATA_HOME": str(ordner / "share")})
    print(r.stdout)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "typ       abschluss" in r.stdout and "tools     date_diff" in r.stdout
    r = subprocess.run([sys.executable, "-m", "kassandra.start", "--config", str(datei), "analyse",
                        "--fragen", "pruefstand/fragen/anschluss.md", "--abschnitt", "13"],
                       capture_output=True, text=True, cwd=WURZEL, timeout=60,
                       env={**__import__("os").environ, "XDG_DATA_HOME": str(ordner / "share")})
    print(r.stdout)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "24 Fragen, 0 Fehler" in r.stdout
    lauf = list((ordner / "share" / "kassandra" / "laeufe").glob("analyse-*.jsonl"))
    zeilen = lauf[0].read_text().splitlines()
    assert len(zeilen) == 24
    zweite = __import__("json").loads(zeilen[1])
    assert zweite["kennung"] == "A1102" and zweite["kette"] == "AK25" and len(zweite["vorherige_fragen"]) == 1


def test_befehl_frage(ordner, config_datei):
    _dienste_im_hintergrund(ordner)
    r = subprocess.run([sys.executable, "-m", "kassandra.start", "--config", str(config_datei()), "frage",
                        "Wie viele Tage bis Weihnachten?"], capture_output=True, text=True, cwd=WURZEL, timeout=60,
                       env={**__import__("os").environ, "XDG_DATA_HOME": str(ordner / "share")})
    print(r.stdout)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "→ date_diff(" in r.stdout and "Tage = " in r.stdout
    assert "\nHallo\n" in r.stdout and "(1 Wort)" in r.stdout
