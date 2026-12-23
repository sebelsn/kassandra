"""IMAP: verbinden, ungelesene Mails finden, holen ohne sie als gelesen zu markieren, auf neue Mails warten (IDLE).

Alles blockierend; der Dienst ruft es über asyncio.to_thread auf. Eine Mail wird erst nach erfolgreichem
Versand der Antwort als gelesen markiert – so geht bei einem Absturz keine verloren.
"""

from __future__ import annotations

import imaplib
import os
import select
import ssl

from ..config import Mail


class Postfach:
    def __init__(self, m: Mail):
        self.m = m
        self.conn: imaplib.IMAP4_SSL | None = None
        self._stopp_r, self._stopp_w = os.pipe()     # weckt ein laufendes IDLE beim Beenden

    def verbinden(self) -> None:
        conn = imaplib.IMAP4_SSL(self.m.imap_server, self.m.imap_port, ssl_context=ssl.create_default_context(),
                                 timeout=self.m.imap_timeout)
        conn.login(self.m.login, self.m.passwort)
        typ, antwort = conn.select(self.m.ordner)
        if typ != "OK":
            try:
                conn.logout()
            except Exception:
                pass
            raise RuntimeError(f"IMAP-Ordner „{self.m.ordner}“ nicht auswählbar: {antwort}")
        self.conn = conn

    def trennen(self) -> None:
        if self.conn is not None:
            try:
                self.conn.logout()
            except Exception:
                pass
            self.conn = None

    def ungelesen(self) -> list[str]:
        _, uids = self.conn.uid("search", None, "UNSEEN")
        return uids[0].decode().split() if uids and uids[0] else []

    def holen(self, uid: str) -> bytes:
        """BODY.PEEK[] setzt \\Seen NICHT."""
        _, daten = self.conn.uid("fetch", uid, "(BODY.PEEK[])")
        return daten[0][1]

    def gelesen(self, uid: str) -> None:
        self.conn.uid("store", uid, "+FLAGS", "\\Seen")

    def stoppen(self) -> None:
        try:
            os.write(self._stopp_w, b"\0")
        except OSError:
            pass

    def warten(self, sekunden: int = 30) -> bool:
        """Ein IDLE-Abschnitt. True, wenn der Server eine neue Mail meldet."""
        conn = self.conn
        tag = conn._new_tag().decode()
        conn.send(f"{tag} IDLE\r\n".encode())
        if not conn.readline():
            raise imaplib.IMAP4.abort("IDLE: Verbindung vom Server geschlossen")
        sock = conn.socket()
        bereit = select.select([sock, self._stopp_r], [], [], sekunden)[0]
        conn.send(b"DONE\r\n")
        neu = False                       # ein EXISTS, das erst beim Beenden kommt, nicht verlieren
        while True:
            zeile = conn.readline()
            if not zeile:                 # sonst kreiste die Schleife mit 100 % CPU
                raise imaplib.IMAP4.abort("IDLE: Verbindung beim Beenden geschlossen")
            if b" EXISTS" in zeile:
                neu = True
            if zeile.startswith(tag.encode() + b" "):
                if zeile.split(None, 2)[1:2] != [b"OK"]:
                    raise imaplib.IMAP4.abort(f"IDLE: Abschluss nicht OK: {zeile[:80]!r}")
                break
        return sock in bereit or neu
