"""kassandra dienst – der Mail-Dienst: wartet per IMAP IDLE auf neue Mails, beantwortet sie und verschickt die
Antwort.

Ablauf je Mail:
  holen (ohne als gelesen zu markieren) → Absender prüfen → Schrittkette (ablauf.py, mit Zeitlimit)
  → Mitschnitt → Antwort senden (3 Versuche) → erst jetzt als gelesen markieren.
Schlägt der Versand fehl, bleibt die fertige Antwort im Speicher; beim nächsten Durchlauf wird nur noch
gesendet, die Schrittkette läuft nicht doppelt. Bei Verbindungsfehlern: neu verbinden nach 30 s.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

from . import ablauf
from . import config as config_modul
from .config import Config
from .mail import lesen, senden
from .mail.postfach import Postfach
from .memory import fakten, gespraechsstand
from .memory.datenbank import Datenbank
from .modell import languagetool
from .modell.embedding import Embedding
from .modell.reranker import Reranker
from . import wiki
from .modell.sprachmodell import Sprachmodell
from .pipeline import wochenmail
from .protokoll import mitschnitt
from .zustand import Schritt, Zustand

log = logging.getLogger("kassandra")

WARTEN_S = 30                 # ein IDLE-Abschnitt
NEU_VERBINDEN_S = 25 * 60     # IDLE spätestens dann erneuern (Server trennen nach ~30 min)
PAUSE_NACH_FEHLER_S = 30
WOCHENMAIL_PAUSE_S = 10 * 60
VERSAND_PAUSEN = (5, 20)      # Pausen zwischen den Versandversuchen
ENTSCHULDIGUNG = "Es tut mir leid, ich konnte deine Anfrage gerade nicht verarbeiten. Versuche es bitte später noch einmal."
NUR_BILD = ("Bilder kann ich im Moment noch nicht ansehen. Schreib mir gern in Worten, worum es geht.")
NICHTS_GEFUNDEN = ("Deine Mail ist angekommen, aber ich habe keinen Text darin gefunden. Vielleicht hat dein Mailprogramm ihn "
                   "ungewöhnlich verpackt. Schick ihn mir bitte noch einmal als reinen Text.")
KURZ_HINWEIS = f"Hinweis: Deine Mail war sehr lang, gelesen habe ich nur die ersten {lesen.MAX_ZEICHEN} Zeichen."
BILD_HINWEIS = "Hinweis: Bilder kann ich noch nicht ansehen – beantwortet habe ich nur den Text."


class Dienst:
    def __init__(self, k: Config):
        self.k = k
        self.offen: dict[str, object] = {}       # Mail-Schlüssel → fertige Antwort, die noch nicht raus ist
        self.erledigt: set[str] = set()          # beantwortet, aber evtl. noch nicht als gelesen markiert
        self.lt = None                           # LanguageTool, solange der Dienst läuft
        self.emb = None                          # Embedding für die Langzeitsuche
        self.wochenmail_ab = 0.0                 # frühestens dann der nächste Versuch
        self.lexikon = None                      # Nachschlagewerk für /kiwix!

    # --- eine Mail ------------------------------------------------------------------------------

    async def _senden(self, msg) -> bool:
        for versuch in range(len(VERSAND_PAUSEN) + 1):
            try:
                await asyncio.to_thread(senden.senden, self.k.mail, msg)
                return True
            except Exception as e:
                log.warning("Versand fehlgeschlagen (Versuch %d): %s", versuch + 1, e)
                if versuch < len(VERSAND_PAUSEN):
                    await asyncio.sleep(VERSAND_PAUSEN[versuch])
        return False

    async def _beantworten(self, e: lesen.Eingang, kenn: str, m, db, r) -> tuple[Zustand, str]:
        """(Formular, Hinweis für die Signatur)."""
        z = Zustand(frage=e.text, gespraech=f"mail_{kenn}", zeit=datetime.now())
        if not e.text:
            z.antwort = NUR_BILD if e.bilder else NICHTS_GEFUNDEN
            return z, ""
        try:
            await asyncio.wait_for(ablauf.beantworten(z, m, self.k, db, r, languagetool=self.lt, embedding=self.emb,
                                                    lexikon=self.lexikon),
                                   self.k.mail.zeitlimit)
        except asyncio.TimeoutError:
            z.schritte.append(Schritt("ablauf", fehler=f"Zeitlimit {self.k.mail.zeitlimit} s überschritten"))
        except asyncio.CancelledError:
            if _wirklich_abgebrochen():
                raise
            z.schritte.append(Schritt("ablauf", fehler="von innen abgebrochen (CancelledError)"))
        except Exception as fehler:            # die Schrittkette darf den Dienst nie anhalten
            log.exception("Schrittkette fehlgeschlagen")
            z.schritte.append(Schritt("ablauf", fehler=f"{type(fehler).__name__}: {fehler}"))
        if not z.antwort:
            z.antwort = ENTSCHULDIGUNG
        return z, " ".join(h for h, gilt in ((BILD_HINWEIS, e.bilder), (KURZ_HINWEIS, e.gekuerzt)) if gilt)

    async def verarbeiten(self, pf: Postfach, uid: str, m, db, r) -> None:
        try:
            e = lesen.zerlegen(uid, await asyncio.to_thread(pf.holen, uid), self.k.mail.pruefserver)
        except Exception as fehler:
            log.warning("Mail %s nicht lesbar: %s", uid, fehler)
            return
        schluessel = e.message_id or f"uid:{uid}"
        if schluessel in self.offen:                       # Antwort liegt fertig vor, nur der Versand fehlte
            log.info("Wiederhole nur den Versand an %s", e.absender)
            if not await self._senden(self.offen[schluessel]):
                raise RuntimeError("SMTP-Versand weiterhin nicht möglich")
            del self.offen[schluessel]
            self.erledigt.add(schluessel)
        if schluessel in self.erledigt:
            await asyncio.to_thread(pf.gelesen, uid)
            return

        mc = self.k.mail
        grund = ""
        if e.absender not in mc.erlaubt:
            grund = "Absender nicht erlaubt"
        elif mc.absender_pruefung != "aus" and not e.bestaetigt:
            log.info("Absender %s nicht bestätigt: %s", e.absender, e.pruefung)
            if mc.absender_pruefung == "streng":
                grund = "Absender nicht bestätigt (SPF/DKIM/DMARC)"
        elif not e.text and not e.bilder and e.automatisch:
            grund = "automatische Mail ohne Text"
        if grund:
            log.info("Ignoriert (%s): %s – %s", grund, e.absender, e.betreff[:60])
            await asyncio.to_thread(pf.gelesen, uid)       # sonst käme sie bei jedem Durchlauf wieder
            return

        neu = e.kennung is None
        kenn = e.kennung or lesen.neue_kennung()
        log.info("Eingang von %s [k%s%s]: %s", e.absender, kenn, ", neu" if neu else "", e.text[:80].replace("\n", " "))
        if e.bestaetigt:
            log.info("Absender bestätigt: %s", e.pruefung)
        for w in e.warnungen:
            log.warning(w)
        z, hinweis = await self._beantworten(e, kenn, m, db, r)
        for f in z.fehler:
            log.warning("Fehler: %s", f)
        for b in z.grammatik:
            log.info("Grammatik %s: „%s“ → %s%s", b["regel"], b["text"], " | ".join(b["vorschlaege"][:3]) or "–",
                     " (korrigiert)" if b["korrigiert"] else "")
        try:
            mitschnitt.schreiben(z, self.k, {"uid": uid, "absender": e.absender, "betreff": e.betreff,
                                             "kennung": kenn, "bestaetigt": e.bestaetigt, "pruefung": e.pruefung,
                                             "bilder": e.bilder})
        except OSError as fehler:
            log.warning("Mitschnitt nicht geschrieben: %s", fehler)
        msg = senden.bauen(mc, e.absender, e.betreff, kenn, z.antwort,
                           senden.signatur(z, hinweis, self.k.sprachmodell.kontext), e.message_id)
        if not await self._senden(msg):
            self.offen[schluessel] = msg
            raise RuntimeError("SMTP-Versand fehlgeschlagen – Antwort gemerkt, der nächste Durchlauf sendet nur erneut")
        dauer = sum(s.dauer_ms for s in z.schritte) / 1000
        log.info("Antwort an %s gesendet (%.1f s, %d Wörter)", e.absender, dauer, len(z.antwort.split()))
        self.erledigt.add(schluessel)
        if len(self.erledigt) > 500:
            self.erledigt = set(list(self.erledigt)[-200:])
        await asyncio.to_thread(pf.gelesen, uid)

    async def alle_ungelesenen(self, pf: Postfach, m, db, r) -> None:
        """Wiederholt die Suche, bis nichts Neues mehr da ist (Mails, die während einer Antwort eintreffen)."""
        versucht: set[str] = set()
        for _ in range(50):
            uids = [u for u in await asyncio.to_thread(pf.ungelesen) if u not in versucht]
            if not uids:
                return
            versucht.update(uids)
            for uid in uids:
                await self.verarbeiten(pf, uid, m, db, r)
        log.warning("Suche nach ungelesenen Mails nach 50 Runden abgebrochen")

    # --- von sich aus ---------------------------------------------------------------------------

    async def wochenmail_pruefen(self, m, db) -> None:
        """Einmal je Woche, wenn etwas ansteht. Fehler halten den Dienst nicht auf; nach WOCHENMAIL_PAUSE_S neuer Versuch."""
        jetzt = datetime.now()
        if not wochenmail.faellig(self.k, jetzt) or time.monotonic() < self.wochenmail_ab:
            return
        self.wochenmail_ab = time.monotonic() + WOCHENMAIL_PAUSE_S
        try:
            kenn = lesen.neue_kennung()
            z = await wochenmail.bauen(self.k, m, jetzt, kenn, fakten.wohnort(db) if db is not None else "")
            if z is None:
                log.info("Wochenmail: nächste Woche steht nichts an")
                wochenmail.erledigt(self.k, jetzt)
                return
            if not z.antwort:
                log.warning("Wochenmail: %s", "; ".join(z.fehler))
                return
            an = self.k.wochenmail.an
            msg = senden.bauen(self.k.mail, an, wochenmail.betreff(jetzt), kenn, z.antwort,
                               senden.signatur(z, kontext=self.k.sprachmodell.kontext), neu=True)
            if not await self._senden(msg):
                return
            wochenmail.erledigt(self.k, jetzt)
            log.info("Wochenmail an %s gesendet (%d Wörter)", an, len(z.antwort.split()))
            if db is not None:
                gespraechsstand.speichern(z, db)
            mitschnitt.schreiben(z, self.k, {"an": an, "betreff": wochenmail.betreff(jetzt), "kennung": kenn})
        except Exception:
            log.exception("Wochenmail fehlgeschlagen")

    # --- Schleife -------------------------------------------------------------------------------

    async def laufen(self) -> None:
        k = self.k
        log.info("Kassandra startet: %s, Ordner „%s“ auf %s, erlaubt: %s", k.mail.adresse, k.mail.ordner,
                 k.mail.imap_server, ", ".join(k.mail.erlaubt))
        if (n := mitschnitt.aufraeumen(k)):
            log.info("%d alte Mitschnitte gelöscht", n)
        db = Datenbank(k.memory_datei) if k.memory.aktiv else None
        try:
            async with Sprachmodell(k.sprachmodell) as m, Reranker(k.reranker) as r, \
                    languagetool.oeffnen(k.grammatik) as self.lt, Embedding(k.embedding) as self.emb, \
                    wiki.oeffnen(k) as self.lexikon:
                while True:
                    pf = Postfach(k.mail)
                    try:
                        await asyncio.to_thread(pf.verbinden)
                        log.info("Verbunden als %s", k.mail.login)
                        await self.alle_ungelesenen(pf, m, db, r)
                        seit = 0
                        while seit < NEU_VERBINDEN_S:
                            await self.wochenmail_pruefen(m, db)
                            neu = await asyncio.to_thread(pf.warten, WARTEN_S)
                            seit += WARTEN_S
                            if neu:
                                await self.alle_ungelesenen(pf, m, db, r)
                                seit = 0
                    except asyncio.CancelledError:
                        pf.stoppen()
                        raise
                    except Exception as fehler:
                        log.warning("%s: %s – neu verbinden in %d s", type(fehler).__name__, fehler,
                                    PAUSE_NACH_FEHLER_S)
                        await asyncio.sleep(PAUSE_NACH_FEHLER_S)
                    finally:
                        try:
                            await asyncio.wait_for(asyncio.to_thread(pf.trennen), 10)
                        except Exception:
                            pass
        finally:
            if db is not None:
                db.close()


def _wirklich_abgebrochen() -> bool:
    """True, wenn DIESE Aufgabe von außen abgebrochen wurde (Beenden). Ein CancelledError von innen
    (Bibliothek, Zeitlimit) zählt nicht."""
    aufgabe = asyncio.current_task()
    return aufgabe is None or aufgabe.cancelling() > 0


def ausfuehren(datei: str | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")
    try:
        k = config_modul.lade(datei)                   # mit Mail-Prüfung: ohne Mail kein Dienst
    except config_modul.ConfigFehler as e:
        for f in e.fehler:
            log.error(f)
        log.error("Konfiguration unbrauchbar – Prüfen mit: kassandra pruefen")
        return 1
    for w in k.warnungen:
        log.warning(w)
    try:
        asyncio.run(Dienst(k).laufen())
    except KeyboardInterrupt:
        log.info("Beendet")
    return 0
