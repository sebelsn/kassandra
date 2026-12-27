"""Befehle am Anfang einer Mail: werden ohne Modell beantwortet.

  /hilfe!            Übersicht
  /merke! Satz       etwas über dich merken (ein Wohnort gilt ab dann fürs Wetter)
  /fakten!           gemerkte Fakten anzeigen
  /vergiss! Nr       einen Fakt vergessen (/vergiss! alle: alle)
  /kiwix!            irgendwo in der Mail: in der Wikipedia nachschlagen (wird aus der Frage entfernt,
                     die Frage läuft dann normal durch die Kette, pipeline/nachschlagen.py)

Ein unbekannter Befehl am Anfang (/wiki!, Tippfehler) wird mit der Übersicht beantwortet, nicht als Frage gelesen.

erledigt() setzt zustand.befehl und .antwort und gibt True zurück; dann laufen keine weiteren Stufen.
"""

from __future__ import annotations

import re

from .config import Config
from .memory import fakten
from .memory.datenbank import Datenbank
from .zustand import Zustand

HILFE = """Das kann ich per Befehl:

/hilfe!         diese Übersicht
/merke! Satz    etwas über dich merken, z. B. /merke! Meine Katze heißt Mimi.
/fakten!        anzeigen, was ich mir über dich gemerkt habe
/vergiss! Nr    einen Fakt vergessen (alle: /vergiss! alle)
/kiwix! Frage   in der Wikipedia nachschlagen, z. B. /kiwix! Wie jagen Raubtiere?
                (ein Begriff in Anführungszeichen wird genau so gesucht)
/dict! Wort     im Wörterbuch (Wiktionary) nachschlagen, z. B. /dict! Schadenfreude

/merke!, /fakten!, /vergiss! und /hilfe! müssen am Anfang der Mail stehen, /kiwix! und /dict! dürfen überall stehen. Mit „/merke! Ich wohne in …“ gilt der Ort ab dann fürs Wetter."""

_BEFEHL = re.compile(r"^\s*/(\w+)!\s*(.*)$", re.S)


async def _ort_pruefen(ort: str) -> str:
    """ok | unbekannt | offen (nicht prüfbar, z. B. kein Netz)."""
    from .werkzeuge import WerkzeugFehler
    from .werkzeuge.wetter import ort_finden
    try:
        await ort_finden(ort)
        return "ok"
    except WerkzeugFehler as e:
        return "unbekannt" if "nicht gefunden" in str(e) else "offen"
    except Exception:
        return "offen"


async def _merke(arg: str, z: Zustand, db: Datenbank, config: Config) -> str:
    if not arg:
        return "Schreibe /merke! und danach den Satz, den ich mir merken soll, zum Beispiel: /merke! Ich arbeite im Schichtdienst."
    ort, hinweis = fakten.ort_aus_fakt(arg), ""
    if ort:
        pruefung = await _ort_pruefen(ort)
        if pruefung == "unbekannt":
            return f"Den Ort „{ort}“ kenne ich nicht, deshalb habe ich nichts gespeichert. Prüfe bitte die Schreibweise."
        hinweis = (f"\nDas Wetter gilt ab jetzt für {ort}." if pruefung == "ok"
                   else f"\nDas Wetter gilt ab jetzt für {ort} (den Ort konnte ich gerade nicht prüfen).")
    status, fid, text = fakten.merken(db, arg, config.fakten.max, gespraech=z.gespraech, jetzt=z.zeit)
    if status == "neu":
        if ort:      # nur ein Wohnort zählt: ältere Ortsangaben ersetzen
            for f in fakten.liste(db):
                if f["id"] != fid and fakten.ort_aus_fakt(f["text"]):
                    fakten.vergessen(db, f["id"])
                    hinweis += f" Ersetzt Nr. {f['id']}."
        return f"Gemerkt (Nr. {fid}): {text}{hinweis}\nMit /fakten! siehst du alles, mit /vergiss! {fid} löschst du es wieder."
    return {"doppelt": f"Das habe ich mir schon gemerkt (Nr. {fid}): {text}",
            "zu_lang": f"Das ist zu lang für einen Fakt (höchstens {fakten.MAX_ZEICHEN} Zeichen). Fasse es bitte kürzer.",
            "voll": f"Ich habe mir schon {config.fakten.max} Fakten gemerkt. Lösche zuerst einen mit /vergiss! "
                    f"und der Nummer (Übersicht: /fakten!).",
            }.get(status, "Schreibe /merke! und danach den Satz, den ich mir merken soll.")


def _fakten(db: Datenbank) -> str:
    liste = fakten.liste(db)
    if not liste:
        return "Ich habe mir noch nichts über dich gemerkt. Mit /merke! und einem Satz kannst du mir etwas beibringen."
    zeilen = [f"Nr. {f['id']}: {f['text']} (gemerkt am {f['erstellt']:%d.%m.%Y}"
              f"{', automatisch' if f['quelle'] == 'auto' else ''})" for f in liste]
    return ("Das habe ich mir über dich gemerkt:\n" + "\n".join(zeilen)
            + "\n\nMit /vergiss! und der Nummer löschst du einen Eintrag, mit /vergiss! alle alles.")


def _vergiss(arg: str, db: Datenbank) -> str:
    if arg.lower() == "alle":
        n = fakten.alle_vergessen(db)
        return f"Vergessen: {n} {'Fakt' if n == 1 else 'Fakten'}." if n else "Es gab nichts zu vergessen."
    m = re.fullmatch(r"(?:#|nr\.?)?\s*(\d{1,9})", arg, re.I)
    if not m:
        return "Schreibe /vergiss! und die Nummer aus /fakten!, zum Beispiel /vergiss! 3, oder /vergiss! alle."
    alt = fakten.vergessen(db, int(m.group(1)))
    return (f"Vergessen (Nr. {m.group(1)}): {alt}" if alt
            else f"Einen Fakt mit der Nummer {m.group(1)} gibt es nicht (mehr). Übersicht: /fakten!")


_IM_TEXT = re.compile(r"[ \t]*/(kiwix|dict)![ \t]*", re.I)


def im_text(z: Zustand) -> None:
    """/kiwix! und /dict! dürfen irgendwo stehen: werden aus der Frage entfernt und im Formular vermerkt."""
    gefunden = {m.group(1).lower() for m in _IM_TEXT.finditer(z.frage or "")}
    if not gefunden:
        return
    if "kiwix" in gefunden:
        z.nachschlagen = "kiwix"
    if "dict" in gefunden:
        z.woerterbuch_befehl = True
    z.frage = "\n".join(zeile.strip() for zeile in _IM_TEXT.sub(" ", z.frage).split("\n")).strip()


async def erledigt(z: Zustand, db: Datenbank | None, config: Config) -> bool:
    im_text(z)
    if (z.nachschlagen or z.woerterbuch_befehl) and not z.frage:
        z.befehl = z.nachschlagen or "dict"
        z.antwort = ("Schreibe hinter /kiwix!, was ich nachschlagen soll, zum Beispiel: /kiwix! Wie jagen Raubtiere? "
                     "Einen Begriff in Anführungszeichen suche ich genau so." if z.nachschlagen else
                     "Schreibe hinter /dict! das Wort, zum Beispiel: /dict! Schadenfreude")
        return True
    m = _BEFEHL.match(z.frage or "")
    if not m:
        return False
    befehl, arg = m.group(1).lower(), m.group(2).strip()
    z.befehl = befehl
    if befehl == "hilfe":
        z.antwort = HILFE
    elif befehl not in ("merke", "fakten", "vergiss"):
        z.antwort = f"Den Befehl /{befehl}! kenne ich nicht. {HILFE}"
    elif db is None or not (config.fakten.aktiv and config.memory.aktiv):
        z.antwort = "Das Gedächtnis ist ausgeschaltet, deshalb kann ich mir nichts merken und nichts anzeigen."
    elif befehl == "merke":
        z.antwort = await _merke(arg, z, db, config)
    elif befehl == "fakten":
        z.antwort = _fakten(db)
    else:
        z.antwort = _vergiss(arg, db)
    return True
