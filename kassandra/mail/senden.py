"""Antwort bauen (Text + HTML, Signatur) und per SMTP über SSL verschicken.

Die Signatur kommt nie vom Modell, sondern aus dem Formular: Gemerktes, Rechenweg, Tokens und Zeiten.
Der Modelltext wird fürs HTML maskiert – kein rohes HTML, keine Bilder (über eine Bild-URL könnte eine
eingeschleuste Anweisung sonst Daten nach außen geben).
"""

from __future__ import annotations

import email.utils
import html
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from ..config import Mail
from ..zustand import Zustand
from .lesen import antwort_betreff

STUFEN = {"analyse": "Analyse", "werkzeuge": "Werkzeuge", "nachschlagen": "Nachschlagen", "woerterbuch": "Wörterbuch",
          "antwort": "Antwort"}

_STIL = """
  body { font-family: -apple-system, sans-serif; font-size: 16px; line-height: 1.6; max-width: 640px;
         margin: 0 auto; padding: 16px; }
  p { margin: 0 0 1em; }
  .sig { font-size: 12px; color: #999; border-top: 1px solid #eee; padding-top: 8px; margin-top: 16px; }
  .klein { font-size: 11px; color: #bbb; }
"""


def _zahl(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def _tausender(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def signatur(z: Zustand, hinweis: str = "", kontext: int = 8192) -> list[tuple[str, bool]]:
    """(Zeile, klein?) – nur Zeilen, für die es Daten gibt. kontext: so viele Tokens fasst ein Modellaufruf."""
    zeilen: list[tuple[str, bool]] = []
    if hinweis:
        zeilen.append((hinweis, False))
    zeilen += [(f"Gemerkt: {t} (Übersicht: /fakten!)", False) for t in z.gemerkt]
    if z.nachschlag is not None and z.nachschlag.modus == "explizit":
        zeilen += [(f"Quelle: Wikipedia, „{a['titel']}“ (Offline-Kopie) – {a['url']}", False)
                   for a in z.nachschlag.artikel]
    elif z.nachschlag is not None and z.nachschlag.modus == "hintergrund" and z.nachschlag.text:
        zeilen += [(f"Hintergrund: Wikipedia, „{a['titel']}“ – {a['url']}", True) for a in z.nachschlag.artikel]
    w = z.woerterbuch
    if w is not None and w["text"]:
        zeilen.append((f"{'Quelle' if w['modus'] == 'explizit' else 'Wörterbuch'}: Wiktionary, „{w['titel']}“ – {w['url']}",
                       w["modus"] != "explizit"))
    for w in z.werkzeuge:
        if w.ok and w.formel:
            zeilen.append((f"Rechenweg: {w.formel}", True))
    # Jeder Modellaufruf hat sein eigenes Fenster: Es zählt der vollste, nicht die Summe
    fenster = max((s.fenster or s.tokens_prompt + s.tokens_antwort for s in z.schritte), default=0)
    dauer = {s.stufe: s.dauer_ms for s in z.schritte if s.stufe in STUFEN}
    parallel = max(dauer.pop("werkzeuge", 0), dauer.pop("nachschlagen", 0), dauer.pop("woerterbuch", 0))   # gleichzeitig
    gesamt = (sum(dauer.values()) + parallel) / 1000
    if fenster:
        zeilen.append((f"Kassandra · {fenster / kontext:.0%} des Kontextfensters genutzt · {_zahl(gesamt)} s".replace("%", " %"), False))
        for s in z.schritte:
            if s.stufe in STUFEN and s.dauer_ms:
                menge = (f"{_tausender(s.tokens_prompt)} Tokens gelesen, {_tausender(s.tokens_antwort)} geschrieben · "
                         if s.tokens_prompt else "")
                zeilen.append((f"{STUFEN[s.stufe]}: {menge}{_zahl(s.dauer_ms / 1000)} s", True))
    zeilen.append(("Befehle: /hilfe!", True))
    return zeilen


def _html_text(text: str) -> str:
    absaetze = [a for a in text.replace("\r\n", "\n").split("\n\n") if a.strip()]
    return "".join(f"<p>{html.escape(a.strip()).replace(chr(10), '<br>')}</p>" for a in absaetze)


def bauen(m: Mail, an: str, betreff: str, kennung: str, text: str, sig: list[tuple[str, bool]],
          antwort_auf: str = "", neu: bool = False) -> MIMEMultipart:
    """neu: Kassandra schreibt von sich aus, der Betreff bekommt kein „Re:“."""
    msg = MIMEMultipart("alternative")
    msg["From"] = m.adresse
    msg["To"] = an
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Subject"] = f"{betreff} [k{kennung}]" if neu else antwort_betreff(betreff, kennung)
    msg["Message-ID"] = email.utils.make_msgid(domain=m.adresse.split("@")[-1] or "kassandra.local")
    if antwort_auf:
        msg["In-Reply-To"] = antwort_auf
        msg["References"] = antwort_auf
    klartext = text + ("\n\n---\n" + "\n".join(z for z, _ in sig) if sig else "")
    msg.attach(MIMEText(klartext, "plain", "utf-8"))
    sig_html = "<br>".join(f'<span class="klein">{html.escape(z).replace(chr(10), "<br>")}</span>' if klein
                           else html.escape(z) for z, klein in sig)
    seite = (f'<!DOCTYPE html>\n<html><head><meta charset="utf-8"><style>{_STIL}</style></head>'
             f'<body>{_html_text(text)}{f"<p class=sig>{sig_html}</p>" if sig else ""}</body></html>')
    msg.attach(MIMEText(seite, "html", "utf-8"))
    return msg


def senden(m: Mail, msg: MIMEMultipart) -> None:
    with smtplib.SMTP_SSL(m.smtp_server, m.smtp_port, context=ssl.create_default_context(),
                          timeout=m.smtp_timeout) as smtp:
        smtp.login(m.login, m.passwort)
        smtp.send_message(msg)
