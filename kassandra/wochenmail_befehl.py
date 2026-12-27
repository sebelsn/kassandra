"""kassandra wochenmail – zeigt die Wochenmail, ohne sie zu verschicken.

  --datum 2027-02-07   so tun, als wäre heute dieser Tag (Wetter gibt es nur für die nächsten 15 Tage)
  --senden             wirklich verschicken; Antworten darauf setzen das Gespräch fort
"""

from __future__ import annotations

import asyncio
from datetime import datetime

from . import config as config_modul
from .mail import lesen, senden
from .memory import fakten, gespraechsstand
from .memory.datenbank import Datenbank
from .modell.sprachmodell import Sprachmodell
from .pipeline import wochenmail


async def _lauf(k, jetzt: datetime, wirklich: bool) -> int:
    kennung = lesen.neue_kennung()
    db = Datenbank(k.memory_datei) if k.memory.aktiv else None
    try:
        async with Sprachmodell(k.sprachmodell) as m:
            z = await wochenmail.bauen(k, m, jetzt, kennung, fakten.wohnort(db) if db is not None else "")
        if z is None:
            print("In der nächsten Woche steht nichts an. Kassandra würde nicht schreiben.")
            return 0
        print(z.kontext.split("#### ", 1)[1].split("\n\n### Regeln", 1)[0])
        print("\n" + "─" * 70 + f"\nBetreff: {wochenmail.betreff(jetzt)}\n\n{z.antwort or '✗ ' + '; '.join(z.fehler)}\n" + "─" * 70)
        print(f"({z.schritte[-1].dauer_ms / 1000:.1f} s, {len(z.antwort.split())} Wörter)")
        if not z.antwort:
            return 1
        if wirklich:
            an = k.wochenmail.an
            await asyncio.to_thread(senden.senden, k.mail, senden.bauen(k.mail, an, wochenmail.betreff(jetzt), kennung,
                                                                      z.antwort, senden.signatur(z, kontext=k.sprachmodell.kontext), neu=True))
            if db is not None:
                gespraechsstand.speichern(z, db)
            print(f"Verschickt an {an}.")
        return 0
    finally:
        if db is not None:
            db.close()


def ausfuehren(datei, datum: str | None, wirklich: bool) -> int:
    try:
        k = config_modul.lade(datei, mail_pruefen=wirklich)
        jetzt = datetime.fromisoformat(datum).replace(hour=17) if datum else datetime.now()
    except config_modul.ConfigFehler as e:
        for f in e.fehler:
            print(f"✗ {f}")
        return 1
    except ValueError:
        print(f"✗ Datum „{datum}“ nicht verstanden. So schreiben: 2027-02-07")
        return 2
    return asyncio.run(_lauf(k, jetzt, wirklich))
