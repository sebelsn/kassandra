"""kassandra pruefen – prüft Konfiguration und alle Dienste, mit Meldungen in Klartext.

Jede Prüfung meldet ✓ (in Ordnung), ! (Warnung: läuft, aber prüfen) oder ✗ (Fehler: so geht es nicht).
"""

from __future__ import annotations

import asyncio
import imaplib
import math
import smtplib
import ssl
import sys
from pathlib import Path

from . import config as config_modul
from .modell.embedding import Embedding
from .modell.reranker import Reranker
from .modell.sprachmodell import Sprachmodell
from .modell.verbindung import DienstFehler


class Ausgabe:
    def __init__(self):
        farbe = sys.stdout.isatty()
        self._f = {"ok": "\033[32m" if farbe else "", "warn": "\033[33m" if farbe else "",
                   "fehler": "\033[31m" if farbe else "", "aus": "\033[0m" if farbe else ""}
        self.fehler = 0
        self.warnungen = 0

    def abschnitt(self, titel: str):
        print(f"\n{titel}")

    def ok(self, text: str):
        print(f"  {self._f['ok']}✓{self._f['aus']} {text}")

    def warnung(self, text: str):
        self.warnungen += 1
        print(f"  {self._f['warn']}!{self._f['aus']} {text}")

    def fehlschlag(self, text: str):
        self.fehler += 1
        print(f"  {self._f['fehler']}✗{self._f['aus']} {text}")

    def info(self, text: str):
        print(f"    {text}")


# --- Einzelprüfungen ----------------------------------------------------------------------

def pruefe_datenordner(k: config_modul.Config, aus: Ausgabe):
    ordner = k.datenordner
    try:
        ordner.mkdir(parents=True, exist_ok=True)
        probe = ordner / ".schreibprobe"
        probe.write_text("ok")
        probe.unlink()
        aus.ok(f"Datenordner {ordner} ist beschreibbar")
    except OSError as e:
        aus.fehlschlag(f"Datenordner {ordner} nicht beschreibbar: {e.strerror}")


async def pruefe_sprachmodell(k: config_modul.Config, aus: Ausgabe):
    s = k.sprachmodell
    async with Sprachmodell(s) as m:
        try:
            if not await m.bereit():
                aus.fehlschlag("Server antwortet, aber das Modell ist noch nicht geladen (503). Etwas warten.")
                return
            aus.ok(f"Server erreichbar ({s.adresse})")
        except DienstFehler as e:
            aus.fehlschlag(e.meldung)
            return

        try:
            namen = await m.modelle()
            if s.modell in namen:
                aus.ok(f"Modell „{s.modell}“ ist geladen")
            elif namen:
                aus.warnung(f"Modell „{s.modell}“ nicht in der Liste des Servers: {', '.join(namen)}")
                if s.server == "llamacpp":
                    aus.info("llama.cpp antwortet trotzdem mit seinem geladenen Modell. Name mit --alias angleichen.")
        except DienstFehler as e:
            aus.warnung(f"Modellliste nicht abrufbar: {e.meldung}")

        n_ctx = await m.kontext_server()
        if n_ctx is None:
            aus.warnung("Server nennt seine Kontextlänge nicht – bitte selbst prüfen.")
        elif n_ctx < s.kontext:
            aus.fehlschlag(f"Server hat nur {n_ctx} Tokens Kontext pro Anfrage, eingestellt sind {s.kontext}. "
                           "[sprachmodell] kontext verringern oder Server mit größerem Kontext starten.")
        else:
            aus.ok(f"Kontext: Server {n_ctx} Tokens, Kassandra nutzt {s.kontext}")

        await _test_antwort(m, aus)
        await _test_json(m, aus)
        await _test_tools(m, aus)
        await _test_denken(m, aus)


async def _test_antwort(m: Sprachmodell, aus: Ausgabe):
    try:
        a = await m.chat([{"role": "user", "content": "Antworte nur mit dem Wort: Hallo"}], max_tokens=20)
    except DienstFehler as e:
        aus.fehlschlag(f"Testanfrage fehlgeschlagen: {e.meldung}")
        return
    tempo = f", {a.tokens_pro_s:.1f} Tokens/s" if a.tokens_pro_s else ""
    aus.ok(f"Testanfrage beantwortet in {a.dauer_s:.1f} s{tempo}: „{a.text[:40]}“")
    if a.denken:
        aus.warnung("Das Modell hat gedacht, obwohl Denken aus war – enable_thinking wird ignoriert. "
                    "Chat-Vorlage prüfen (llama-server mit --jinja?).")


async def _test_json(m: Sprachmodell, aus: Ausgabe):
    schema = {"type": "object",
              "properties": {"typ": {"type": "string", "enum": ["frage", "aussage"]},
                             "zahl": {"type": "integer"}},
              "required": ["typ", "zahl"], "additionalProperties": False}
    frage = ("Ordne den Satz „Das Wetter ist schön.“ ein und gib als zahl die Sieben zurück. "
             "Schreibe den typ bewusst GROSS.")
    try:
        a = await m.chat([{"role": "user", "content": frage}], json_schema=schema, max_tokens=100)
        d = a.json()
    except DienstFehler as e:
        aus.fehlschlag(f"JSON-Schema-Anfrage fehlgeschlagen: {e.meldung}")
        return
    except ValueError as e:
        aus.fehlschlag(f"JSON-Schema wird nicht eingehalten: {e}. Text: {a.text[:80]!r}")
        return
    if isinstance(d, dict) and d.get("typ") in ("frage", "aussage") and isinstance(d.get("zahl"), int) \
            and set(d) == {"typ", "zahl"}:
        aus.ok(f"JSON-Schema wird erzwungen: {d}")
    else:
        aus.fehlschlag(f"JSON-Schema wird nicht erzwungen (erlaubte Werte oder Felder verletzt): {d}")


async def _test_tools(m: Sprachmodell, aus: Ausgabe):
    tool = {"type": "function", "function": {
        "name": "uhrzeit", "description": "Liefert die aktuelle Uhrzeit für eine Stadt.",
        "parameters": {"type": "object", "properties": {"stadt": {"type": "string"}}, "required": ["stadt"]}}}
    try:
        a = await m.chat([{"role": "user", "content": "Wie spät ist es gerade in Berlin?"}],
                         tools=[tool], tool_choice="auto", max_tokens=150)
    except DienstFehler as e:
        aus.fehlschlag(f"Tool-Anfrage fehlgeschlagen: {e.meldung}")
        return
    if a.tool_aufrufe and a.tool_aufrufe[0].name == "uhrzeit":
        aus.ok(f"Tool-Aufrufe funktionieren: uhrzeit({a.tool_aufrufe[0].argumente})")
    else:
        aus.warnung(f"Kein Tool-Aufruf erkannt. Antwort: {a.text[:80]!r}. "
                    "Bei llama.cpp muss der Server mit --jinja laufen.")


async def _test_denken(m: Sprachmodell, aus: Ausgabe):
    try:
        a = await m.chat([{"role": "user", "content": "Was ist 17 mal 23? Antworte nur mit der Zahl."}],
                         denken="low", max_tokens=1024)
    except DienstFehler as e:
        aus.fehlschlag(f"Anfrage mit Denken fehlgeschlagen: {e.meldung}")
        return
    if a.denken:
        aus.ok(f"Denken lässt sich einschalten ({len(a.denken)} Zeichen Denkprozess, {a.dauer_s:.1f} s), "
               f"Antwort: „{a.text[:20]}“")
    else:
        aus.warnung("Mit Denken kam kein Denkprozess zurück. Liefert der Server reasoning_content "
                    "(llama-server: --reasoning-format)? Oder ignoriert die Vorlage enable_thinking?")
    if a.abgeschnitten:
        aus.warnung("Antwort mit Denken wurde abgeschnitten (max_tokens erreicht).")


def _kosinus(a, b) -> float:
    za = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return za / na if na else 0.0


async def pruefe_embedding(k: config_modul.Config, aus: Ausgabe):
    saetze = ["Der Hund bellt laut im Garten.", "Ein Hund kläfft draußen.", "Die Börse schließt im Plus."]
    async with Embedding(k.embedding) as e:
        try:
            v = await e.dicht(saetze)
        except DienstFehler as f:
            aus.fehlschlag(f.meldung)
            return
        aus.ok(f"Dichte Vektoren: {e.dimension} Dimensionen ({k.embedding.adresse})")
        nah, fern = _kosinus(v[0], v[1]), _kosinus(v[0], v[2])
        if nah > fern:
            aus.ok(f"Ähnliche Sätze liegen näher beieinander ({nah:.2f} gegenüber {fern:.2f})")
        else:
            aus.warnung(f"Ähnliche Sätze liegen nicht näher beieinander ({nah:.2f} gegenüber {fern:.2f}) – "
                        "richtiges Modell?")
        if k.embedding.colbert:
            try:
                mats = await e.colbert(saetze[:1])
                aus.ok(f"ColBERT-Vektoren: {mats[0].shape[0]} Tokens × {mats[0].shape[1]} Dimensionen")
            except DienstFehler as f:
                aus.fehlschlag(f"{f.meldung} (falls der Server das nicht kann: [embedding] colbert = false)")


async def pruefe_reranker(k: config_modul.Config, aus: Ausgabe):
    frage = "Wie hoch ist der Mount Everest?"
    texte = ["Kartoffeln wachsen unter der Erde.", "Der Mount Everest ist 8848 Meter hoch."]
    async with Reranker(k.reranker) as r:
        try:
            w = await r.bewerten(frage, texte)
        except DienstFehler as f:
            aus.fehlschlag(f.meldung)
            return
        if w[1] > w[0]:
            aus.ok(f"Reranker erreichbar und sortiert sinnvoll ({w[1]:.2f} gegenüber {w[0]:.2f})")
        else:
            aus.warnung(f"Reranker antwortet, sortiert aber falsch ({w[1]:.2f} gegenüber {w[0]:.2f})")


async def pruefe_grammatik(k: config_modul.Config, aus: Ausgabe):
    from .modell.languagetool import LanguageTool
    gk = k.grammatik
    if gk.modus == "aus":
        aus.warnung("Grammatikprüfung ist aus ([grammatik] modus = aus).")
        return
    async with LanguageTool(gk) as lt:
        try:
            version = await lt.version()
            treffer = await lt.pruefen("Ich habe einen Häuser gesehen.")
        except DienstFehler as f:
            aus.fehlschlag(f"{f.meldung} – LanguageTool-Server starten (Vorlage: deploy/languagetool.service) "
                           "oder [grammatik] modus = \"aus\" setzen.")
            return
    erkannt = any(t.regel not in gk.ignorieren for t in treffer)
    (aus.ok if erkannt else aus.warnung)(
        f"LanguageTool {version} unter {gk.adresse}, Sprache {gk.sprache}, Modus „{gk.modus}“"
        + ("" if erkannt else " – erkennt aber den Testfehler „einen Häuser“ nicht. Sprache richtig?"))


async def pruefe_wiki(k: config_modul.Config, aus: Ausgabe):
    import time
    from . import wiki
    wk = k.wiki
    if not wk.aktiv or not wk.zim.strip():
        aus.warnung("Nachschlagewerk nicht eingerichtet ([wiki] zim leer oder aktiv = false): /kiwix! findet nichts.")
        return
    oeffner = wiki.oeffnen(k)
    lexikon = oeffner.laden()
    if lexikon is None:
        aus.fehlschlag(f"Nachschlagewerk: {oeffner.grund}")
        return
    zim, zerleger = lexikon.zim, lexikon.zerleger
    aus.ok(f"ZIM-Datei {wk.zim}: {zim.eintraege:,} Artikel, Sprache {zim.sprache}".replace(",", "."))
    try:
        treffer = zim.suchen("Berlin", 3)
        artikel = zim.titel("Berlin")
    except Exception as e:
        aus.fehlschlag(f"Suche in der ZIM-Datei: {type(e).__name__}: {e}")
        return
    if not treffer or artikel is None:
        aus.warnung("Suche nach „Berlin“ ohne Treffer – hat die ZIM-Datei einen Volltextindex?")
        return
    artikel = zim.laden(artikel)
    stuecke = zerleger.zerlegen(artikel.text)
    laengen = [zerleger.zaehlen(s) for s in stuecke]
    aus.ok(f"Artikel „{artikel.titel}“: {len(artikel.text):,} Zeichen, {len(stuecke)} Abschnitte, ".replace(",", ".")
           + f"{min(laengen)}–{max(laengen)} Tokens (höchstens {zerleger.tokens})")
    if max(laengen) > 510:
        aus.fehlschlag("Ein Abschnitt ist länger als 510 Tokens – die NPU würde ihn abschneiden.")
    async with Embedding(k.embedding) as e:
        try:
            beginn = time.monotonic()
            await e.dicht(stuecke[:4])
            je = (time.monotonic() - beginn) / min(4, len(stuecke))
        except DienstFehler as f:
            aus.fehlschlag(f.meldung)
            return
    aus.info(f"Embedding je Abschnitt etwa {je:.2f} s: ein Artikel wie dieser kostet etwa {je * len(stuecke):.0f} s")


def _pruefe_stichworte(k: config_modul.Config, aus: Ausgabe):
    """Zeigt, wie die Einträge der letzten und nächsten zwölf Monate eingeteilt werden – zum Nachbessern der Liste."""
    from collections import Counter
    from datetime import date, timedelta
    from .werkzeuge import _stichworte, kalender, zeitkonto

    p = _stichworte.pfad(k)
    if p is None or not p.is_file():
        aus.info(f"Stichworte für frei/Dienst: Standard. Zum Anpassen kalender-stichworte.beispiel.txt nach {p} kopieren.")
    else:
        try:
            worte, meldungen = _stichworte.zerlegen(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as e:
            aus.fehlschlag(f"{p} nicht lesbar: {e}")
            return
        aus.ok(f"Stichworte: {len(worte['frei'])} für frei, {len(worte['dienst'])} für Dienst ({p})")
        for m in meldungen:
            aus.warnung(f"{_stichworte.DATEI}, {m}")
    worte = _stichworte.laden(k)
    aus.info(f"Ohne Eintrag frei: {', '.join(worte['immer frei']) or 'keine Regel'}")
    angaben, meldungen = zeitkonto.laden(k)
    for m in meldungen:
        aus.warnung(f"{zeitkonto.DATEI}, {m}")
    if not angaben.wochenstunden:
        aus.info(f"Zeitkonto: nicht eingerichtet. Dafür zeitkonto.beispiel.txt nach {zeitkonto.pfad(k)} kopieren und ausfüllen.")
    else:
        aus.ok(f"Zeitkonto: {zeitkonto.dauer(angaben.soll)} Soll je Arbeitstag, " + (
            f"Stand {zeitkonto.dauer(angaben.stand)} am {angaben.stand_am:%d.%m.%Y}" if angaben.stand is not None
            else "noch kein Kontostand eingetragen"))
    heute = date.today()
    termine, _ = kalender.termine_lesen(k.werkzeuge.kalender, heute - timedelta(days=365), heute + timedelta(days=365))
    if angaben.wochenstunden:
        ab = angaben.stand_am + timedelta(days=1) if angaben.stand_am else heute
        plan = zeitkonto.planen([t for t in termine if (t["letzter_tag"] or zeitkonto.als_datum(t["beginn"])) >= ab],
                                ab, heute + timedelta(days=365), worte, angaben.soll)
        aus.info(f"Zeitkonto ab {ab:%d.%m.%Y}: {len(plan.dienst)} Arbeitstage, üblich {zeitkonto.dauer(plan.plus)} Plus; "
                 f"{len(plan.abbummeln)} Tage Abbummeln")
        for tag, (titel, netto) in list(plan.anders.items())[:10]:
            aus.info(f"Andere Dauer am {tag:%d.%m.%Y}: {titel}, {zeitkonto.dauer(netto)} netto, "
                     f"Zeitkonto {zeitkonto.dauer(plan.buchung[tag])}")
        for tag in plan.ohne_zeit[:10]:
            aus.info(f"Dienst ohne Uhrzeit am {tag:%d.%m.%Y}: zählt als null")
    gruppen: dict[str, Counter] = {"dienst": Counter(), "frei": Counter(), "": Counter()}
    for t in termine:
        gruppen[_stichworte.art(t, worte)][t["titel"]] += 1
    for a, name in (("dienst", "Dienst"), ("frei", "Frei"), ("", "Keins von beidem")):
        if gruppen[a]:
            aus.info(f"{name}: " + ", ".join(f"{titel} {n}×" for titel, n in gruppen[a].most_common(12)))


async def pruefe_werkzeuge(k: config_modul.Config, aus: Ausgabe):
    import glob
    import os
    from datetime import date, timedelta
    from . import werkzeuge
    from .werkzeuge import WerkzeugFehler, etf, kalender, wetter

    aus.ok(f"Verfügbar: {', '.join(werkzeuge.namen(k))}")
    wz = k.werkzeuge
    if not wz.kalender:
        aus.warnung("Kein Kalender eingestellt ([werkzeuge] kalender) – Fragen nach Terminen bleiben unbeantwortet.")
    elif not os.path.isdir(wz.kalender):
        aus.fehlschlag(f"Kalenderordner {wz.kalender} nicht gefunden oder kein Zugriff.")
    else:
        dateien = glob.glob(os.path.join(wz.kalender, "**", "*.ics"), recursive=True)
        termine, kaputt = await asyncio.to_thread(kalender.termine_lesen, wz.kalender, date.today(),
                                                  date.today() + timedelta(days=13))
        text = f"Kalender: {len(dateien)} .ics-Dateien, {len(termine)} Termine in den nächsten 14 Tagen"
        (aus.warnung if kaputt else aus.ok)(text + (f", {kaputt} nicht lesbar" if kaputt else ""))
        await asyncio.to_thread(_pruefe_stichworte, k, aus)
        if not dateien:
            aus.warnung("Der Kalenderordner enthält keine .ics-Dateien – richtiger Ordner?")
    try:
        breite, laenge, name = await wetter.ort_finden(wz.heimatort)
        aus.ok(f"Ortssuche: Heimatort „{wz.heimatort}“ gefunden ({name}, {breite:.2f}/{laenge:.2f})")
        if abs(breite - wz.breite) > 0.5 or abs(laenge - wz.laenge) > 0.5:
            aus.warnung(f"[werkzeuge] breite/laenge ({wz.breite}/{wz.laenge}) passen nicht zum Heimatort – "
                        f"für Sonnen- und Mondzeiten {breite:.2f}/{laenge:.2f} eintragen.")
    except WerkzeugFehler as e:
        aus.warnung(f"Ortssuche für das Wetter: {e}")
    if wz.etf and not etf.yfinance_da():
        aus.warnung("ETF ist eingeschaltet, aber das Paket yfinance fehlt: pip install -e '/pfad/zu/kassandra[etf]'")


def _imap(m: config_modul.Mail) -> str:
    with imaplib.IMAP4_SSL(m.imap_server, m.imap_port, timeout=m.imap_timeout) as c:
        c.login(m.login, m.passwort)
        status, _ = c.select(m.ordner, readonly=True)
        if status != "OK":
            raise RuntimeError(f"Ordner „{m.ordner}“ gibt es nicht")
        c.logout()
    return "ok"


def _smtp(m: config_modul.Mail) -> str:
    kontext = ssl.create_default_context()
    if m.smtp_port == 465:
        with smtplib.SMTP_SSL(m.smtp_server, m.smtp_port, timeout=m.smtp_timeout, context=kontext) as s:
            s.login(m.login, m.passwort)
    else:
        with smtplib.SMTP(m.smtp_server, m.smtp_port, timeout=m.smtp_timeout) as s:
            s.starttls(context=kontext)
            s.login(m.login, m.passwort)
    return "ok"


async def pruefe_mail(k: config_modul.Config, aus: Ausgabe):
    m = k.mail
    try:
        await asyncio.to_thread(_imap, m)
        aus.ok(f"IMAP-Anmeldung bei {m.imap_server} als {m.login}, Ordner „{m.ordner}“ vorhanden")
    except imaplib.IMAP4.error as e:
        aus.fehlschlag(f"IMAP-Anmeldung abgelehnt: {e}")
    except Exception as e:
        aus.fehlschlag(f"IMAP bei {m.imap_server}:{m.imap_port} nicht erreichbar: {e}")
    try:
        await asyncio.to_thread(_smtp, m)
        aus.ok(f"SMTP-Anmeldung bei {m.smtp_server}:{m.smtp_port}")
    except smtplib.SMTPAuthenticationError:
        aus.fehlschlag("SMTP-Anmeldung abgelehnt – Passwort oder Login falsch?")
    except Exception as e:
        aus.fehlschlag(f"SMTP bei {m.smtp_server}:{m.smtp_port} nicht erreichbar: {e}")


def pruefe_memory(k: config_modul.Config, aus: Ausgabe):
    if not k.memory.aktiv:
        aus.warnung("Memory ist ausgeschaltet ([memory] aktiv = false) – Kassandra merkt sich nichts.")
        return
    from .memory import fakten
    from .memory.datenbank import Datenbank
    try:
        with Datenbank(k.memory_datei) as db:
            n = db.anzahl()
            f, ort = fakten.anzahl(db), fakten.wohnort(db)
            vektoren = db.sql.execute("SELECT COUNT(*) FROM vektoren WHERE modell = ? AND art = 'turn'",
                                      (k.embedding.modell,)).fetchone()[0]
            kanten = db.sql.execute("SELECT COUNT(*) FROM kanten").fetchone()[0]
            themen = db.sql.execute("SELECT COUNT(*) FROM themen WHERE titel != ''").fetchone()[0]
    except Exception as e:
        aus.fehlschlag(f"Datenbank {k.memory_datei} nicht nutzbar: {e}")
        return
    aus.ok(f"Datenbank {k.memory_datei}: {n} gespeicherte Turns; "
           f"Kassandra sieht die letzten {k.memory.turns} Turns der letzten {k.memory.max_minuten:g} Minuten")
    if k.memory.langzeit:
        aus.ok(f"Langzeitsuche: {vektoren} von {n} Turns durchsuchbar, {kanten} Kanten im Graphen, {themen} Themen"
               + (" (fehlende werden beim nächsten Turn nachgeholt)" if vektoren < n else ""))
    if k.fakten.aktiv:
        aus.ok(f"{f} Fakten über dich gemerkt; automatisch merken: {k.fakten.auto}"
               + (f"; Wohnort fürs Wetter: {ort} (statt {k.werkzeuge.heimatort})" if ort else ""))


# --- Ablauf -------------------------------------------------------------------------------

async def _alle(k: config_modul.Config, aus: Ausgabe, ohne_mail: bool):
    aus.abschnitt("Sprachmodell")
    await pruefe_sprachmodell(k, aus)
    aus.abschnitt("Embedding")
    await pruefe_embedding(k, aus)
    aus.abschnitt("Reranker")
    await pruefe_reranker(k, aus)
    aus.abschnitt("Werkzeuge")
    await pruefe_werkzeuge(k, aus)
    aus.abschnitt("Grammatik")
    await pruefe_grammatik(k, aus)
    aus.abschnitt("Nachschlagewerk")
    await pruefe_wiki(k, aus)
    aus.abschnitt("Memory")
    pruefe_memory(k, aus)
    if not ohne_mail:
        aus.abschnitt("Mail")
        await pruefe_mail(k, aus)


def ausfuehren(datei: str | None = None, ohne_mail: bool = False) -> int:
    aus = Ausgabe()
    aus.abschnitt("Konfiguration")
    try:
        k = config_modul.lade(datei, mail_pruefen=not ohne_mail)
    except config_modul.ConfigFehler as e:
        for w in e.warnungen:
            aus.warnung(w)
        for f in e.fehler:
            aus.fehlschlag(f)
        print(f"\nKonfiguration unbrauchbar ({config_modul.finde_datei(datei)}). Dienste wurden nicht geprüft.")
        return 1
    aus.ok(f"{k.datei} gelesen")
    for w in k.warnungen:
        aus.warnung(w)
    pruefe_datenordner(k, aus)

    asyncio.run(_alle(k, aus, ohne_mail))

    print()
    if aus.fehler:
        print(f"{aus.fehler} Fehler, {aus.warnungen} Warnungen – Kassandra ist so nicht startklar.")
        return 1
    print(f"Alles in Ordnung ({aus.warnungen} Warnungen)." if aus.warnungen else "Alles in Ordnung.")
    return 0
