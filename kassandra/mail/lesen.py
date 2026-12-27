"""Eingehende Mail zerlegen: Absender, Betreff, Text ohne Zitate, Gesprächskennung, Bestätigung des Absenders.

Alles ohne Netz – die Funktionen bekommen eine fertige email.message.Message und sind dadurch einfach zu testen.
"""

from __future__ import annotations

import email
import re
import secrets
from dataclasses import dataclass, field
from email.header import decode_header
from email.message import Message

from . import htmltext

MAX_ZEICHEN = 10_000            # rund 3000 Tokens; steht einmal im Kontext (8192) jeder Station, neben Material und Antwort

# --- Dekodieren ---------------------------------------------------------------------------------

def bytes_lesen(daten: bytes, zeichensatz) -> str:
    """Unbekannter oder kaputter Zeichensatz fällt auf UTF-8, dann Latin-1 zurück."""
    for zs in (zeichensatz, "utf-8"):
        if not zs:
            continue
        try:
            return daten.decode(zs, errors="replace")
        except (LookupError, UnicodeError):
            continue
    return daten.decode("latin-1", errors="replace")


def kopf_lesen(wert: str) -> str:
    teile = []
    for teil, zs in decode_header(wert or ""):
        teile.append(bytes_lesen(teil, zs) if isinstance(teil, bytes) else teil)
    return "".join(teile)


def absender(von: str) -> str:
    m = re.search(r"<(.+?)>", von)
    return (m.group(1) if m else von).lower().strip()


# --- Text ohne Zitate ---------------------------------------------------------------------------
# Abgeschnitten wird ab der Kopfzeile, die das Mailprogramm über den alten Verlauf setzt („Am … schrieb …:“, „Von: …“ mit
# Kopfblock). „>“-Zeilen davor gehören zur Mail: Manche Programme rücken eingefügten Text so ein. „Am … schrieb …:“ zählt
# auch eingerückt, so schreibt es Apple Mail.
# Eine Weiterleitung sieht ähnlich aus, dort ist der alte Text aber der Inhalt und bleibt stehen.
_ZITATKOPF = re.compile(r"^\s*(Am .+ (schrieb|schrieben)\b.*:|On .+ wrote:|"
                        r"-{2,}\s*(Ursprüngliche Nachricht|Original Message)\s*-{2,})\s*$", re.I)
_WEITERLEITUNG = re.compile(r"^\s*(Anfang der weitergeleiteten (Nachricht|E-Mail):|Begin forwarded message:|"
                            r"-{2,}\s*(Weitergeleitete Nachricht|Forwarded message)\s*-{2,})\s*$", re.I)
_VON = re.compile(r"^\s*(Von|From):\s.+$", re.I)
_KOPFZEILE = re.compile(r"^\s*(Gesendet|An|Betreff|Datum|Cc|Sent|To|Subject|Date|Antwort an|Reply-To):", re.I)
_EINZUG = re.compile(r"^(>\s?)+")


def _ist_zitatkopf(zeilen: list[str], i: int) -> bool:
    """Auch über zwei Zeilen umbrochen, und in anderen Sprachen: eine Zeile mit Adresse und „:“ direkt vor „>“."""
    nackt = [_EINZUG.sub("", z).strip() for z in zeilen[i:i + 2]]
    if nackt[0] and any(_ZITATKOPF.match(" ".join(nackt[:n])) for n in (1, 2)):
        return True
    if zeilen[i].startswith(">"):
        return False
    folgende = next((z for z in zeilen[i + 1:] if z.strip()), "")
    if folgende.startswith(">") and re.search(r"\S+@\S+.*:\s*$", zeilen[i]):
        return True
    return bool(_VON.match(zeilen[i])) and sum(bool(_KOPFZEILE.match(z)) for z in zeilen[i + 1:i + 6]) >= 2


def ohne_zitat(text: str) -> str:
    zeilen = text.splitlines()
    raus = []
    for i, zeile in enumerate(zeilen):
        nackt = _EINZUG.sub("", zeile)
        if _WEITERLEITUNG.match(nackt):
            rest = [_EINZUG.sub("", z) for z in zeilen[i + 1:]]
            raus += ["Weitergeleiteter Text:", "\n".join(z for z in rest if not (_VON.match(z) or _KOPFZEILE.match(z))).strip()]
            break
        if _ist_zitatkopf(zeilen, i):
            break
        raus.append(nackt)
    return "\n".join(raus).strip()


def _teile(msg: Message, art: str) -> str:
    """Alle Textteile dieser Art hintereinander. Apple Mail teilt den Text an Bildern und Anhängen auf."""
    stuecke = []
    for teil in msg.walk():
        if teil.get_content_type() == art and teil.get_content_disposition() != "attachment":
            stuecke.append(bytes_lesen(teil.get_payload(decode=True) or b"", teil.get_content_charset()).strip())
    return "\n\n".join(s for s in stuecke if s)


def text(msg: Message) -> str:
    """Klartext ohne Zitate; gibt es keinen, der Text aus dem HTML-Teil."""
    return ohne_zitat(_teile(msg, "text/plain")) or ohne_zitat(htmltext.lesen(_teile(msg, "text/html")))


def bilder(msg: Message) -> int:
    return sum(1 for t in msg.walk() if t.get_content_type().startswith("image/"))


# --- Gesprächskennung im Betreff ----------------------------------------------------------------

_KENNUNG = re.compile(r"\[k([a-f0-9]{6})\]", re.I)
_ANTWORT = re.compile(r"\s*(re|aw)\s*:", re.I)


def kennung(betreff: str) -> str | None:
    m = _KENNUNG.search(betreff or "")
    return m.group(1).lower() if m else None


def neue_kennung() -> str:
    return secrets.token_hex(3)


def antwort_betreff(betreff: str, kenn: str) -> str:
    """„Re: …“ (bzw. vorhandenes Re:/AW:) mit Kennung am Ende, einzeilig."""
    b = " ".join((betreff or "").split())
    if not _ANTWORT.match(b):
        b = f"Re: {b}" if b else "Re:"
    return b if _KENNUNG.search(b) else f"{b} [k{kenn}]"


# --- Absender bestätigt? --------------------------------------------------------------------------

def _passt(domain: str, absender_domain: str) -> bool:
    d, a = domain.strip('"<>').lower(), absender_domain.lower()
    return bool(d) and (d == a or a.endswith("." + d) or d.endswith("." + a))


def absender_bestaetigt(msg: Message, adresse: str, pruefserver: str = "") -> tuple[bool, str]:
    """Wertet nur den OBERSTEN Authentication-Results-Kopf aus (den des eigenen Providers):
    dmarc=pass, oder dkim/spf=pass mit zur Absenderadresse passender Domain. Dazu der Name des prüfenden Servers.
    Ist pruefserver gesetzt, zählt der Kopf nur, wenn er von diesem Server (oder einer Subdomain) stammt."""
    koepfe = msg.get_all("Authentication-Results") or []
    if not koepfe:
        return False, "kein Authentication-Results-Kopf"
    erster = " ".join(str(koepfe[0]).split())
    dom = adresse.split("@")[-1]
    server = (erster.split(";")[0].split() or ["unbekannt"])[0]
    if pruefserver and server.lower() != pruefserver and not server.lower().endswith("." + pruefserver):
        return False, f"Prüfvermerk von {server[:80]} statt von {pruefserver}"
    for m in re.finditer(r"\b(dkim|spf|dmarc)=(\w+)([^;]*)", erster, re.I):
        verfahren, urteil, rest = m.group(1).lower(), m.group(2).lower(), m.group(3)
        if urteil != "pass":
            continue
        if verfahren == "dmarc":
            return True, f"dmarc=pass, geprüft von {server}"
        muster = r"header\.(?:d|i)=@?([^\s;]+)" if verfahren == "dkim" else r"smtp\.(?:mailfrom|helo)=([^\s;]+)"
        d = re.search(muster, rest, re.I)
        domain = d.group(1).split("@")[-1] if d else ""
        if _passt(domain, dom):
            return True, f"{verfahren}=pass ({domain}), geprüft von {server}"
    return False, "keine passende bestandene Prüfung: " + erster[:160]


# --- Alles zusammen -------------------------------------------------------------------------------

@dataclass
class Eingang:
    uid: str
    absender: str
    betreff: str
    text: str
    message_id: str
    kennung: str | None
    bilder: int = 0
    bestaetigt: bool = False
    pruefung: str = ""
    datum: str = ""
    gekuerzt: bool = False
    automatisch: bool = False       # Abwesenheitsnotiz o. ä.
    warnungen: list[str] = field(default_factory=list)


def zerlegen(uid: str, roh: bytes, pruefserver: str = "") -> Eingang:
    msg = email.message_from_bytes(roh)
    von = absender(kopf_lesen(msg.get("From", "")))
    betreff = kopf_lesen(msg.get("Subject", ""))
    ok, info = absender_bestaetigt(msg, von, pruefserver)
    e = Eingang(uid=uid, absender=von, betreff=betreff, text=text(msg), message_id=msg.get("Message-ID", "").strip(),
                kennung=kennung(betreff), bilder=bilder(msg), bestaetigt=ok, pruefung=info,
                datum=msg.get("Date", ""), automatisch=msg.get("Auto-Submitted", "no").strip().lower() != "no")
    if re.search(r"^Kassandra · [\d.]+ (?:Tokens|% des Kontextfensters)", e.text, re.M):
        e.warnungen.append("Im Mailtext steht noch eine frühere Antwort: Zitat nicht erkannt")
    if len(e.text) > MAX_ZEICHEN:
        e.warnungen.append(f"sehr lange Nachricht: {len(e.text)} Zeichen, gelesen werden {MAX_ZEICHEN}")
        e.text = e.text[:MAX_ZEICHEN].rsplit(None, 1)[0] + " …"
        e.gekuerzt = True
    return e
