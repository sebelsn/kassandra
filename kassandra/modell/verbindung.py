"""Gemeinsame HTTP-Verbindung zu einem Dienst, über Unix-Socket oder Netzwerk.

Alle Fehler werden in DienstFehler übersetzt, mit einem Satz, den man ohne Python-Kenntnisse versteht.
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import aiohttp


class DienstFehler(Exception):
    """Ein Dienst ist nicht erreichbar oder hat unbrauchbar geantwortet."""

    def __init__(self, dienst: str, meldung: str, status: int | None = None):
        super().__init__(f"{dienst}: {meldung}")
        self.dienst = dienst
        self.meldung = meldung
        self.status = status


class Verbindung:
    """Eine Verbindung zu einem Dienst. Verwendung:  async with Verbindung(...) as v: await v.post(...)"""

    def __init__(self, name: str, adresse: str, zeitlimit: float = 60.0):
        self.name = name
        self.adresse = adresse.rstrip("/")
        self.zeitlimit = zeitlimit
        self._sitzung: aiohttp.ClientSession | None = None
        if self.adresse.startswith("unix://"):
            self.socket: str | None = self.adresse[len("unix://"):]
            self.basis = "http://localhost"
        else:
            self.socket = None
            self.basis = self.adresse

    async def __aenter__(self) -> "Verbindung":
        return self

    async def __aexit__(self, *_):
        await self.schliessen()

    def _sitzung_holen(self) -> aiohttp.ClientSession:
        if self._sitzung is None or self._sitzung.closed:
            connector = aiohttp.UnixConnector(path=self.socket) if self.socket else aiohttp.TCPConnector()
            self._sitzung = aiohttp.ClientSession(connector=connector)
        return self._sitzung

    async def schliessen(self):
        if self._sitzung is not None and not self._sitzung.closed:
            await self._sitzung.close()

    def _wo(self) -> str:
        return f"unter {self.socket}" if self.socket else f"unter {self.basis}"

    async def anfrage(self, methode: str, pfad: str, daten: Any = None,
                      zeitlimit: float | None = None, formular: dict | None = None) -> Any:
        """Schickt eine Anfrage und gibt die JSON-Antwort zurück (oder Text, wenn es kein JSON ist).
        daten gehen als JSON, formular als application/x-www-form-urlencoded (z. B. für LanguageTool)."""
        if self.socket and not os.path.exists(self.socket):
            raise DienstFehler(self.name, _socket_fehlt(self.socket))
        limit = aiohttp.ClientTimeout(total=zeitlimit or self.zeitlimit)
        url = self.basis + pfad
        senden = {"data": formular} if formular is not None else {"json": daten}
        try:
            try:
                return await self._einmal(methode, url, pfad, limit, senden)
            except (aiohttp.ClientOSError, aiohttp.ServerDisconnectedError):
                # Der Dienst hat eine ruhende Verbindung geschlossen („Broken pipe“ nach einer Pause). Einmal mit frischer Verbindung wiederholen.
                await self.schliessen()
                return await self._einmal(methode, url, pfad, limit, senden)
        except DienstFehler:
            raise
        except asyncio.TimeoutError:
            raise DienstFehler(self.name, f"keine Antwort innerhalb von {zeitlimit or self.zeitlimit:.0f} s "
                                          f"({pfad}) – Dienst überlastet oder Zeitlimit zu knapp?") from None
        except aiohttp.ClientConnectorError as e:
            if isinstance(e.os_error, PermissionError):
                raise DienstFehler(self.name, f"keine Berechtigung für den Socket {self._wo()} – "
                                              "läuft Kassandra unter dem richtigen Benutzer bzw. in der richtigen Gruppe?") from None
            raise DienstFehler(self.name, f"Verbindung {self._wo()} abgelehnt – läuft der Dienst?") from None
        except aiohttp.ClientError as e:
            raise DienstFehler(self.name, f"Verbindungsfehler {self._wo()}: {type(e).__name__}: {e}") from None

    async def _einmal(self, methode: str, url: str, pfad: str, limit, senden: dict) -> Any:
        async with self._sitzung_holen().request(methode, url, timeout=limit, **senden) as antwort:
            text = await antwort.text()
            if antwort.status >= 400:
                raise DienstFehler(self.name, _http_meldung(antwort.status, pfad, text), antwort.status)
            if not text:
                return None
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text

    async def get(self, pfad: str, zeitlimit: float | None = None) -> Any:
        return await self.anfrage("GET", pfad, zeitlimit=zeitlimit)

    async def post(self, pfad: str, daten: Any, zeitlimit: float | None = None) -> Any:
        return await self.anfrage("POST", pfad, daten, zeitlimit=zeitlimit)

    async def post_formular(self, pfad: str, felder: dict, zeitlimit: float | None = None) -> Any:
        return await self.anfrage("POST", pfad, zeitlimit=zeitlimit, formular=felder)


def _http_meldung(status: int, pfad: str, text: str) -> str:
    auszug = " ".join(text.split())[:300]
    if status == 404:
        return f"Endpunkt {pfad} gibt es nicht (404) – falscher Servertyp oder Funktion nicht eingeschaltet? {auszug}"
    if status == 503:
        return f"Dienst noch nicht bereit (503), lädt vielleicht noch das Modell. {auszug}"
    return f"Fehler {status} bei {pfad}: {auszug}"


def _socket_fehlt(socket: str) -> str:
    """Unterscheidet: Socket wirklich weg, oder nur für diesen Benutzer unsichtbar (fehlende Rechte)."""
    import getpass
    ordner = os.path.dirname(socket) or "/"
    # Den ersten Ordner auf dem Weg suchen, den dieser Benutzer nicht betreten darf.
    weg = ""
    for teil in ordner.strip("/").split("/"):
        weg += "/" + teil
        if os.path.isdir(weg) and not os.access(weg, os.X_OK):
            return (f"kein Zugriff auf den Ordner {weg} – der Benutzer „{getpass.getuser()}“ darf ihn nicht "
                    f"betreten und sieht deshalb den Socket {socket} nicht. Benutzer in die Gruppe des "
                    "Ordners aufnehmen oder die Rechte des Dienstes anpassen (siehe: ls -ld " + weg + ").")
        if not os.path.exists(weg):
            return f"kein Socket unter {socket} – den Ordner {weg} gibt es nicht. Läuft der Dienst?"
    return f"kein Socket unter {socket} – läuft der Dienst?"
