"""Gemeinsamer Abruf von JSON aus dem Internet für Werkzeuge (Wetter, Geokodierung, Kurse)."""

from __future__ import annotations

import asyncio

import aiohttp

from . import WerkzeugFehler

KENNUNG = "Kassandra/0.1 (privater E-Mail-Assistent)"


async def json_holen(url: str, parameter: dict | None = None, kopf: dict | None = None,
                     zeitlimit: float = 10.0, dienst: str = "Dienst"):
    kopf = {"User-Agent": KENNUNG, **(kopf or {})}
    try:
        async with aiohttp.ClientSession() as sitzung:
            async with sitzung.get(url, params=parameter, headers=kopf,
                                   timeout=aiohttp.ClientTimeout(total=zeitlimit)) as antwort:
                if antwort.status == 429:
                    raise WerkzeugFehler(f"{dienst}: zu viele Anfragen (429), bitte später erneut")
                if antwort.status >= 400:
                    raise WerkzeugFehler(f"{dienst}: Fehler {antwort.status}")
                return await antwort.json(content_type=None)
    except WerkzeugFehler:
        raise
    except asyncio.TimeoutError:
        raise WerkzeugFehler(f"{dienst} antwortet nicht (Zeitlimit {zeitlimit:.0f} s)") from None
    except aiohttp.ClientError as e:
        raise WerkzeugFehler(f"{dienst} nicht erreichbar ({type(e).__name__})") from None
