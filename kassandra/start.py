"""Befehlszeile:  kassandra <befehl>"""

from __future__ import annotations

import argparse
import os
import sys


def main(argv: list[str] | None = None) -> int:
    os.umask(0o077)      # Datenbank und Mitschnitte enthalten Mails: neue Dateien nur für den eigenen Benutzer
    p = argparse.ArgumentParser(prog="kassandra", description="Kassandra – lokaler E-Mail-Assistent")
    p.add_argument("--config", help="Pfad zu kassandra.toml "
                                    "(Standard: $KASSANDRA_CONFIG, sonst ~/.config/kassandra/kassandra.toml)")
    befehle = p.add_subparsers(dest="befehl", metavar="befehl")

    pr = befehle.add_parser("pruefen", help="Konfiguration und alle Dienste prüfen")
    pr.add_argument("--ohne-mail", action="store_true", help="IMAP/SMTP-Anmeldung überspringen")

    befehle.add_parser("dienst", help="Mail-Dienst starten (wartet auf Mails und beantwortet sie)")

    gr = befehle.add_parser("grammatik", help="Antworten eines Laufs oder Mitschnitte nachträglich mit LanguageTool prüfen")
    gr.add_argument("pfad", help="JSONL aus laeufe/, eine Mitschnitt-Datei oder ein Ordner mit Mitschnitten")

    wm = befehle.add_parser("wochenmail", help="Wochenmail zeigen, ohne sie zu verschicken")
    wm.add_argument("--datum", help="so tun, als wäre heute dieser Tag, z. B. 2027-02-07")
    wm.add_argument("--senden", action="store_true", help="wirklich verschicken")

    zi = befehle.add_parser("zitate", help="Zitate für die Wochenmail aus der Wikiquote sammeln")
    zi.add_argument("zim", help="die Wikiquote von Kiwix, z. B. /ai_data/kiwix/wikiquote_de_all_nopic.zim")

    rg = befehle.add_parser("regeln", help="alle Sonderregeln zeigen und wie oft sie gegriffen haben")
    rg.add_argument("--tage", type=int, default=30, help="Mitschnitte der letzten Tage auswerten (Standard 30)")
    rg.add_argument("--kurz", action="store_true", help="nur eine Zeile je Regel")

    for name, hilfe in (("analyse", "Fragen nur durch die Analyse-Stufe schicken"),
                        ("frage", "Fragen durch die bisher gebaute Schrittkette schicken")):
        an = befehle.add_parser(name, help=hilfe)
        an.add_argument("frage", nargs="?", help="die Frage (oder --fragen für einen ganzen Katalog)")
        an.add_argument("--vorher", action="append", default=[], help="vorherige Frage im Gespräch (mehrfach möglich)")
        an.add_argument("--thema", default="", help="Thema des vorherigen Turns")
        an.add_argument("--wert", default="", help="letztes Ergebnis des vorherigen Turns, z. B. „42 km“")
        an.add_argument("--gespraech", default="", help="Name des Gesprächs: frühere Turns laden, neuen speichern")
        an.add_argument("--vergessen", action="store_true", help="Turns dieses Gesprächs vorher löschen")
        an.add_argument("--denkstufe", choices=["aus", "low", "medium", "high"],
                        help="Denken der Antwortstufe für diesen Lauf (zum Vergleich); Standard aus [pipeline]")
        an.add_argument("--ohne-langzeit", action="store_true", help="keine Erinnerungen aus anderen Gesprächen")
        an.add_argument("--ohne-kurzfassung", action="store_true", help="laufende Kurzfassung ausschalten (zum Vergleich)")
        an.add_argument("--ohne-hintergrund", action="store_true",
                        help="kein Wiki-Hintergrund bei Faktenfragen ohne /kiwix! (zum Vergleich)")
        an.add_argument("--ohne-regel", action="append", default=[], metavar="NAME",
                        help="Sonderregel für diesen Lauf abschalten (mehrfach möglich; Namen: kassandra regeln)")
        an.add_argument("--json", action="store_true", help="ganzes Formular als JSON ausgeben")
        an.add_argument("--fragen", help="Fragenkatalog, z. B. pruefstand/fragen/benchmark.md")
        an.add_argument("--nur", default="", help="nur diese Kennungen, z. B. B1001,B1002")
        an.add_argument("--abschnitt", default="", help="nur diese Abschnitte, z. B. 8,9")

    a = p.parse_args(argv)
    if a.befehl == "pruefen":
        from .pruefen import ausfuehren
        return ausfuehren(a.config, ohne_mail=a.ohne_mail)
    if a.befehl == "grammatik":
        from .grammatik_befehl import ausfuehren
        return ausfuehren(a.config, a.pfad)
    if a.befehl == "wochenmail":
        from .wochenmail_befehl import ausfuehren
        return ausfuehren(a.config, a.datum, a.senden)
    if a.befehl == "zitate":
        from .zitate import ausfuehren
        return ausfuehren(a.config, a.zim)
    if a.befehl == "regeln":
        from .regeln import ausfuehren
        return ausfuehren(a.config, a.tage, a.kurz)
    if a.befehl == "dienst":
        from .dienst import ausfuehren
        return ausfuehren(a.config)
    if a.befehl in ("analyse", "frage"):
        from .lauf_befehl import ausfuehren
        return ausfuehren(a.config, "analyse" if a.befehl == "analyse" else "antwort",
                          a.frage, a.vorher, a.thema, a.wert, a.json, a.fragen, a.nur, a.abschnitt,
                          a.gespraech, a.vergessen, a.ohne_kurzfassung, a.denkstufe, a.ohne_langzeit,
                          a.ohne_hintergrund, a.ohne_regel)
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
