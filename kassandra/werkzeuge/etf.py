"""etf: aktueller Kurs eines ETF oder einer Aktie über Yahoo (yfinance), Symbol oder ISIN.

ISINs werden gezielt auf den Xetra-Handelsplatz (.DE) aufgelöst,
damit Kurse in Euro kommen; unbereinigter Schlusskurs für den Vortagesvergleich; ein Kurs gilt nur kurz als
frisch. Ohne das Paket yfinance (pip install 'kassandra[etf]') wird das Werkzeug nicht angeboten.
"""

from __future__ import annotations

import asyncio
import importlib.util
import re
import time

from . import Kontext, WerkzeugFehler, parameter, werkzeug, zahl
from ._netz import json_holen

URL_SUCHE = "https://query2.finance.yahoo.com/v1/finance/search"
_BROWSER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Kassandra/0.1"}   # Yahoo lehnt andere Kennungen oft mit 429 ab
_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")
_kurse: dict[str, tuple[float, dict]] = {}


def yfinance_da() -> bool:
    return importlib.util.find_spec("yfinance") is not None


async def isin_aufloesen(isin: str) -> str | None:
    try:
        d = await json_holen(URL_SUCHE, {"q": isin}, kopf=_BROWSER, zeitlimit=8, dienst="Yahoo-Suche")
    except WerkzeugFehler:
        return None
    treffer = (d or {}).get("quotes") or []
    xetra = next((q["symbol"] for q in treffer if str(q.get("symbol", "")).endswith(".DE")), None)
    return xetra or (treffer[0].get("symbol") if treffer else None)


def _verlauf(symbol: str):
    """Läuft in einem Thread (yfinance ist synchron)."""
    import yfinance as yf
    t = yf.Ticker(symbol)
    verlauf = t.history(period="5d", auto_adjust=False)
    meta = getattr(t, "history_metadata", None) or {}
    return t.ticker, verlauf, meta


def kurs_text(symbol, name, kurs, waehrung, tag, aenderung, prozent) -> str:
    zeilen = [f"symbol: {symbol}", f"name: {name}", f"kurs: {zahl(kurs, 2)} {waehrung}".rstrip(),
              f"letzter_handelstag: {tag}"]
    if aenderung is not None:
        vz = "+" if aenderung >= 0 else ""
        zeilen.append(f"änderung_zum_vortag: {vz}{zahl(aenderung, 2)} ({vz}{zahl(prozent, 2)} %)")
    return "\n".join(zeilen)


@werkzeug("etf",
          "Ruft den aktuellen Kurs eines ETF oder einer Aktie ab (während der Handelszeit den letzten Kurs, sonst den "
          "Schlusskurs) samt Änderung zum Vortag. Akzeptiert Yahoo-Symbole (z. B. ISPA.DE, EUNY.DE, ISDE.L) und "
          "ISINs (z. B. IE00B4L5Y983). Nutze dieses Tool, wenn nach ETF-, Aktien- oder Fondskursen gefragt wird.",
          parameter({"symbol": {"type": "string", "description": "Ticker-Symbol (z. B. ISPA.DE) oder ISIN (z. B. IE00B4L5Y983)"}}),
          verfuegbar=lambda c: c.werkzeuge.etf and yfinance_da())
async def etf(args: dict, k: Kontext) -> dict:
    anfrage = str(args.get("symbol") or "").upper().strip()
    if not anfrage:
        raise WerkzeugFehler("Kein Symbol oder keine ISIN angegeben")
    frisch = k.config.werkzeuge.etf_frisch_s if k.config else 1800
    if anfrage in _kurse and time.time() - _kurse[anfrage][0] < frisch:
        return _kurse[anfrage][1]
    symbol = (await isin_aufloesen(anfrage) or anfrage) if _ISIN.match(anfrage) else anfrage
    try:
        echtes_symbol, verlauf, meta = await asyncio.wait_for(asyncio.to_thread(_verlauf, symbol), timeout=25)
    except asyncio.TimeoutError:
        raise WerkzeugFehler("Yahoo antwortet nicht (Zeitlimit 25 s)") from None
    except Exception as e:
        raise WerkzeugFehler(f"Kursabruf fehlgeschlagen ({type(e).__name__})") from None
    gueltig = verlauf[verlauf["Close"].notna()] if not verlauf.empty else verlauf
    if gueltig.empty:
        raise WerkzeugFehler(f"Keine Kursdaten für „{anfrage}“ – Symbol/ISIN prüfen oder vor Börsenöffnung")
    kurs = round(float(gueltig.iloc[-1]["Close"]), 2)
    vortag = float(gueltig.iloc[-2]["Close"]) if len(gueltig) > 1 else None
    aenderung = round(kurs - vortag, 2) if vortag else None
    prozent = round(aenderung / vortag * 100, 2) if vortag else None
    name = meta.get("longName") or meta.get("shortName") or echtes_symbol
    roh = {"text": kurs_text(echtes_symbol, name, kurs, meta.get("currency", ""),
                             gueltig.index[-1].strftime("%Y-%m-%d"), aenderung, prozent),
           "wert": kurs, "einheit": meta.get("currency", ""), "quelle": f"https://finance.yahoo.com/quote/{echtes_symbol}"}
    _kurse[anfrage] = (time.time(), roh)
    return roh
