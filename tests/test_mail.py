"""Mail: Zerlegen, Absenderprüfung, Antwort bauen, Dienst mit nachgebautem Postfach."""

import email
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import pytest

from kassandra import config, dienst as dienst_modul
from kassandra.mail import lesen, senden
from kassandra.zustand import Schritt, WerkzeugErgebnis, Zustand

ROH = """From: =?utf-8?q?Erika?= <Ich@Example.de>
To: kassandra@example.de
Subject: =?utf-8?q?Fr=C3=BChschicht?= [k1A2b3C]
Message-ID: <abc@example.de>
Authentication-Results: mx.example.de; dkim=pass header.d=example.de; spf=pass smtp.mailfrom=ich@example.de
Content-Type: text/plain; charset=utf-8

Wann ist mein nächster Frühdienst?
Von: 05.12. an bitte.

Am 20.12.2026 um 10:00 schrieb Kassandra <kassandra@example.de>:
> alte Antwort
Ganz alte Antwort ohne Zeichen
""".encode()


def test_zerlegen():
    e = lesen.zerlegen("7", ROH)
    assert e.absender == "ich@example.de" and e.betreff == "Frühschicht [k1A2b3C]"
    assert e.text == "Wann ist mein nächster Frühdienst?\nVon: 05.12. an bitte."
    assert e.kennung == "1a2b3c" and e.message_id == "<abc@example.de>"
    assert e.bestaetigt and e.pruefung == "dkim=pass (example.de), geprüft von mx.example.de"


def test_zitat_outlook():
    text = "Danke!\n\nVon: Kassandra <k@x.de>\nGesendet: Montag\nAn: ich\nBetreff: Re: …\n\nAlte Antwort"
    assert lesen.ohne_zitat(text) == "Danke!"


WEBINAR = "Vom Prompt zum Skill\nLernen Sie, wie Agentic AI mit Skills arbeitet."
KOPF = "Von: Anbieter <news@example.com>\nBetreff: Webinar\nDatum: 22. Dezember 2026 um 10:00:00 MEZ\nAn: ich@example.de\n\n"
VERLAUF = "\n\nAm 22.12.2026 um 23:00 schrieb Kassandra\n<kassandra@example.de>:\n\n> Alte Antwort\n> noch mehr"


def _text(*teile):
    m = MIMEMultipart()
    for art, inhalt in teile:
        m.attach(MIMEText(inhalt, art, "utf-8"))
    return lesen.zerlegen("1", m.as_bytes()).text


def test_eingefuegter_text_bleibt():
    eingerueckt = "".join(f"> {z}\n" for z in WEBINAR.splitlines())
    assert _text(("plain", eingerueckt)) == WEBINAR                                  # Programm rückt Eingefügtes ein
    assert _text(("plain", eingerueckt + VERLAUF)) == WEBINAR                        # der alte Verlauf nicht
    assert _text(("plain", "Was hältst du davon?\n" + eingerueckt)) == "Was hältst du davon?\n" + WEBINAR
    assert _text(("plain", "\n\n"), ("plain", WEBINAR)) == WEBINAR                   # erster Teil leer
    assert _text(("plain", "Hallo." + VERLAUF)) == "Hallo."
    assert _text(("plain", "Hallo.\n\nLe 22 déc., Kassandra <k@example.de> a écrit :\n> alt")) == "Hallo."
    assert "Lernen Sie" in _text(("plain", "Von: Dr. Muster\nDatum: 14.01.\n" + WEBINAR))      # kein Mailkopf


def test_eingerueckter_zitatkopf():
    """Apple Mail rückt auch die Zeile „Am … schrieb …:“ ein. Bleibt das Zitat stehen, liest Kassandra ihre alte Antwort als Frage."""
    zitat = "> Am 23.12.2026 um 17:45 schrieb kassandra@example.de:\n> \n> \ufeff\n> Guten Abend! Alte Antwort.\n> \n> Kassandra · 2.949 Tokens"
    assert _text(("plain", "Ist das Buch besser?\n\n" + zitat)) == "Ist das Buch besser?"
    umbrochen = zitat.replace("schrieb kassandra", "schrieb Kassandra\n> <kassandra").replace(".de:", ".de>:")
    assert _text(("plain", "Ist das Buch besser?\n\n" + umbrochen)) == "Ist das Buch besser?"
    assert _text(("plain", "> Eingefügt.\n\n" + zitat)) == "Eingefügt."
    assert _text(("plain", zitat)) == ""
    for signatur in ("Kassandra · 2.949 Tokens", "Kassandra · 19 % des Kontextfensters genutzt · 6,3 s"):
        unerkannt = MIMEText("Hallo.\n\nVom Bot:\nGuten Abend! Alte Antwort.\n\n" + signatur, "plain", "utf-8")
        assert "Zitat nicht erkannt" in lesen.zerlegen("1", unerkannt.as_bytes()).warnungen[0]


def test_weiterleitung_ist_inhalt():
    weiter = "Anfang der weitergeleiteten Nachricht:\n\n" + KOPF + WEBINAR
    assert _text(("plain", "Lohnt sich das?\n\n" + weiter)) == "Lohnt sich das?\n\nWeitergeleiteter Text:\n" + WEBINAR
    assert _text(("plain", "\n".join("> " + z for z in weiter.splitlines()))) == "Weitergeleiteter Text:\n" + WEBINAR


def test_nur_html():
    seite = ("<html><head><style>p{color:red}</style></head><body><h2>Vom Prompt zum&nbsp;Skill</h2>"
             "<div style='display:none'>Geheimer Text</div><p>Für <b>Einsteiger</b> &amp; Profis</p><ul><li>Skills<li>Agenten</ul>"
             "<div>Am 22.12.2026 schrieb Kassandra &lt;k@example.de&gt;:</div><blockquote>Alte Antwort</blockquote></body></html>")
    assert _text(("html", seite)) == "Vom Prompt zum Skill\n\nFür Einsteiger & Profis\n- Skills\n- Agenten"
    assert _text(("plain", " \n"), ("html", "<p>Hallo<br>Welt</p>")) == "Hallo\nWelt"
    assert _text(("html", "<blockquote><p>" + WEBINAR.split("\n")[0] + "</p></blockquote>")) == "Vom Prompt zum Skill"


def test_sehr_lange_mail_wird_gekuerzt():
    m = MIMEText("Wort " * 5000, "plain", "utf-8")
    e = lesen.zerlegen("1", m.as_bytes())
    assert e.gekuerzt and len(e.text) <= lesen.MAX_ZEICHEN + 2 and e.text.endswith("Wort …") and e.warnungen


def test_absender_bestaetigt():
    def msg(kopf):
        m = email.message.Message()
        if kopf:
            m["Authentication-Results"] = kopf
        return m
    assert lesen.absender_bestaetigt(msg("mx; dmarc=pass header.from=a.de"), "x@a.de") == (True, "dmarc=pass, geprüft von mx")
    assert lesen.absender_bestaetigt(msg("mx; dkim=pass header.d=mail.a.de"), "x@a.de")[0]
    assert not lesen.absender_bestaetigt(msg("mx; dkim=pass header.d=boese.de; spf=fail"), "x@a.de")[0]
    assert lesen.absender_bestaetigt(msg(None), "x@a.de") == (False, "kein Authentication-Results-Kopf")


@pytest.mark.parametrize("server, ok", [("anbieter.de", True), ("MX1.Anbieter.de", True), ("fremd.de", False),
                                        ("boeseanbieter.de", False), ("anbieter.de.fremd.de", False), ("", False)])
def test_nur_dem_eigenen_pruefserver_glauben(server, ok):
    m = email.message.Message()
    m["Authentication-Results"] = f"{server}; dmarc=pass header.from=a.de"
    m["Authentication-Results"] = "anbieter.de; dmarc=pass header.from=a.de"       # weiter unten: zählt nicht
    assert lesen.absender_bestaetigt(m, "x@a.de", "anbieter.de")[0] is ok


async def test_dienst_ignoriert_fremden_pruefvermerk(umgebung):
    k, gesendet, _, _ = umgebung
    k.mail.pruefserver = "anbieter.de"
    pf = _Postfach({"1": _roh(auth="fremd.de; dmarc=pass"), "2": _roh(auth="anbieter.de; dmarc=pass", mid="<m2@x>")})
    await dienst_modul.Dienst(k).alle_ungelesenen(pf, None, None, None)
    assert pf.gelesene == ["1", "2"] and len(gesendet) == 1


def test_antwort_betreff():
    assert lesen.antwort_betreff("Hallo", "abc123") == "Re: Hallo [kabc123]"
    assert lesen.antwort_betreff("AW: Hallo [kabc123]", "ffffff") == "AW: Hallo [kabc123]"
    assert lesen.antwort_betreff("", "abc123") == "Re: [kabc123]"


def _mail(**werte):
    m = config.Mail(adresse="kassandra@example.de", login="k", passwort="p", imap_server="imap.example.de",
                    smtp_server="smtp.example.de", erlaubt=["ich@example.de"], absender_pruefung="streng")
    for n, w in werte.items():
        setattr(m, n, w)
    return m


def test_bauen_mit_signatur_und_maskiertem_html():
    z = Zustand(frage="?", antwort="x", gemerkt=["Meine Katze heißt Mimi."],
                werkzeuge=[WerkzeugErgebnis("execute_python", formel="a = 2\n=> 2")],
                schritte=[Schritt("analyse", dauer_ms=2300, tokens_prompt=1500, tokens_antwort=90),
                          Schritt("antwort", dauer_ms=4000, tokens_prompt=600, tokens_antwort=100)])
    sig = senden.signatur(z, "Hinweis!")
    msg = senden.bauen(_mail(), "ich@example.de", "Hallo", "abc123", 'Erste Zeile\n<img src="http://x">\n\nZweiter Absatz',
                       sig, "<abc@example.de>")
    assert msg["Subject"] == "Re: Hallo [kabc123]" and msg["In-Reply-To"] == "<abc@example.de>"
    assert msg["Message-ID"].endswith("@example.de>")
    klartext, seite = [t.get_payload(decode=True).decode() for t in msg.get_payload()]
    assert "\n---\nHinweis!\nGemerkt: Meine Katze heißt Mimi. (Übersicht: /fakten!)\nRechenweg: a = 2\n=> 2\n" in klartext
    assert ("Kassandra · 19 % des Kontextfensters genutzt · 6,3 s\nAnalyse: 1.500 Tokens gelesen, 90 geschrieben · 2,3 s\n"
            "Antwort: 600 Tokens gelesen, 100 geschrieben · 4,0 s\nBefehle: /hilfe!") in klartext
    assert "<img" not in seite and "&lt;img" in seite and "<p>Zweiter Absatz</p>" in seite


# --- Dienst mit nachgebautem Postfach -----------------------------------------------------------

def _roh(von="ich@example.de", betreff="Frage", text="Wie spät ist es?", auth="mx; dmarc=pass", bild=False, mid="<m1@x>"):
    m = MIMEMultipart()
    m["From"], m["Subject"], m["Message-ID"] = von, betreff, mid
    if auth:
        m["Authentication-Results"] = auth
    if text:
        m.attach(MIMEText(text, "plain", "utf-8"))
    if bild:
        from email.mime.image import MIMEImage
        m.attach(MIMEImage(b"GIF89a", "gif"))
    return m.as_bytes()


class _Postfach:
    def __init__(self, mails):
        self.mails, self.gelesene = mails, []

    def holen(self, uid):
        return self.mails[uid]

    def gelesen(self, uid):
        self.gelesene.append(uid)

    def ungelesen(self):
        return [u for u in self.mails if u not in self.gelesene]


@pytest.fixture
def umgebung(monkeypatch, tmp_path):
    k = config.Config(mail=_mail())
    k.dienst.datenordner = str(tmp_path)
    gesendet, fehlschlaege = [], []

    def senden_attrappe(m, msg):
        if fehlschlaege and fehlschlaege.pop(0):
            raise OSError("SMTP weg")
        gesendet.append(msg)

    async def beantworten(z, m, kk, db=None, r=None, bis="antwort", **_):
        z.antwort = f"Antwort auf: {z.frage}"
        z.schritte.append(Schritt("antwort", dauer_ms=1000, tokens_prompt=10, tokens_antwort=5))
        return z

    async def schnell(_):
        return None
    monkeypatch.setattr(senden, "senden", senden_attrappe)
    monkeypatch.setattr(dienst_modul.ablauf, "beantworten", beantworten)
    monkeypatch.setattr(dienst_modul.asyncio, "sleep", schnell)
    return k, gesendet, fehlschlaege, tmp_path


async def test_dienst_beantwortet_und_markiert(umgebung):
    k, gesendet, _, ordner = umgebung
    pf = _Postfach({"1": _roh(), "2": _roh(von="fremd@boese.de", mid="<m2@x>"),
                    "3": _roh(auth="mx; dkim=fail", mid="<m3@x>"), "4": _roh(text="", mid="<m4@x>")})
    d = dienst_modul.Dienst(k)
    await d.alle_ungelesenen(pf, None, None, None)
    assert pf.gelesene == ["1", "2", "3", "4"]
    assert len(gesendet) == 2                                   # fremd und unbestätigt: ignoriert, leer: Auskunft
    assert dienst_modul.NICHTS_GEFUNDEN in gesendet[1].get_payload()[0].get_payload(decode=True).decode()
    erste = gesendet[0]
    assert erste["To"] == "ich@example.de" and erste["Subject"].startswith("Re: Frage [k")
    assert "Antwort auf: Wie spät ist es?" in erste.get_payload()[0].get_payload(decode=True).decode()
    assert len(list((ordner / "mitschnitte").glob("*/*.json"))) == 2


async def test_nur_bild(umgebung):
    k, gesendet, _, _ = umgebung
    pf = _Postfach({"1": _roh(text="", bild=True)})
    await dienst_modul.Dienst(k).alle_ungelesenen(pf, None, None, None)
    assert dienst_modul.NUR_BILD in gesendet[0].get_payload()[0].get_payload(decode=True).decode()


async def test_versand_scheitert_dann_nur_noch_senden(umgebung, monkeypatch):
    k, gesendet, fehlschlaege, _ = umgebung
    fehlschlaege.extend([True, True, True])
    zaehler = []
    original = dienst_modul.ablauf.beantworten

    async def zaehlend(*a, **kw):
        zaehler.append(1)
        return await original(*a, **kw)
    monkeypatch.setattr(dienst_modul.ablauf, "beantworten", zaehlend)
    pf = _Postfach({"1": _roh()})
    d = dienst_modul.Dienst(k)
    with pytest.raises(RuntimeError, match="Antwort gemerkt"):
        await d.alle_ungelesenen(pf, None, None, None)
    assert pf.gelesene == [] and not gesendet and len(d.offen) == 1
    await d.alle_ungelesenen(pf, None, None, None)           # nächster Durchlauf: nur senden
    assert len(gesendet) == 1 and pf.gelesene == ["1"] and len(zaehler) == 1 and not d.offen


async def test_schrittkette_wirft(umgebung, monkeypatch):
    k, gesendet, _, _ = umgebung

    async def kaputt(*a, **kw):
        raise ValueError("kaputt")
    monkeypatch.setattr(dienst_modul.ablauf, "beantworten", kaputt)
    await dienst_modul.Dienst(k).alle_ungelesenen(_Postfach({"1": _roh()}), None, None, None)
    assert dienst_modul.ENTSCHULDIGUNG in gesendet[0].get_payload()[0].get_payload(decode=True).decode()


def test_mitschnitt_aufraeumen(tmp_path):
    import os
    import time
    from kassandra.protokoll import mitschnitt
    k = config.Config()
    k.dienst.datenordner = str(tmp_path)
    alt = mitschnitt.schreiben(Zustand(frage="alt", zeit=datetime(2026, 1, 5)), k)
    neu = mitschnitt.schreiben(Zustand(frage="neu"), k)
    os.utime(alt, (time.time() - 100 * 86400,) * 2)
    assert mitschnitt.aufraeumen(k) == 1 and not alt.exists() and neu.exists() and not alt.parent.exists()


def test_nur_gepruefte_verschluesselung():
    """Ohne eigenen Kontext prüft imaplib/smtplib das Zertifikat nicht, dann ginge das Passwort an jeden, der sich dazwischensetzt."""
    from pathlib import Path
    import re
    aufrufe = [(p.name, m.group(0)) for p in (Path(__file__).parent.parent / "kassandra").rglob("[!.]*.py")
               for m in re.finditer(r"(imaplib\.IMAP4\w*|smtplib\.SMTP(_SSL)?)\([^\"].*(\n.*)?", p.read_text(encoding="utf-8"))]
    assert len(aufrufe) == 4
    for datei, aufruf in aufrufe:
        assert "_SSL(" in aufruf and "ssl.create_default_context()" in aufruf, (datei, aufruf)
