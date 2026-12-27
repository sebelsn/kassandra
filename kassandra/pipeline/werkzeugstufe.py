"""Werkzeugstufe: das Modell ruft die Tools auf, die die Analyse verlangt hat.

Liest:     zustand.analyse (tools, gesucht), .frage, .zeit, .gespraechsstand, .vorherige_fragen
Schreibt:  zustand.werkzeuge, ein Schritt „werkzeuge“, ggf. Eingriffe

Ablauf: Nur die von der Analyse verlangten Tools werden angeboten. In der ersten Runde muss das Modell
ein Tool aufrufen (tool_choice=required) – die Analyse hat ja schon entschieden, dass eins nötig ist.
Ergebnisse gehen als Tool-Nachrichten zurück; das Modell darf in Folgerunden nachlegen oder einen
Fehler korrigieren. Schluss, wenn alle verlangten Tools ein gültiges Ergebnis haben, nichts Neues kommt
oder die Runden aufgebraucht sind.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

from .. import prompts, regeln, werkzeuge
from ..config import Config
from ..modell.sprachmodell import Sprachmodell
from ..modell.verbindung import DienstFehler
from ..werkzeuge import _zeitbezug
from ..werkzeuge.wetter import VORHERSAGE_TAGE
from ..zeit import zeitstempel
from ..zustand import Schritt, Zustand
from .analyse import hinweis


def nachrichten(z: Zustand) -> list[dict]:
    a = z.analyse
    zeilen = [zeitstempel(z.zeit), hinweis(z)]
    if a.gesucht:
        zeilen.append(f"[Bereits erkannt, was gesucht wird: {a.gesucht}]")
    zeilen.append(z.frage)
    return [{"role": "system", "content": prompts.lade("werkzeuge")},
            {"role": "user", "content": "\n".join(t for t in zeilen if t)}]


def _tage(angabe: str, heute: date) -> set[date]:
    try:
        von, bis = _zeitbezug.lesen(angabe, heute)
    except werkzeuge.WerkzeugFehler:
        return set()
    return {von + timedelta(days=i) for i in range(min((bis - von).days, 60) + 1)}


async def _wetter_ergaenzen(z: Zustand, kontext: werkzeuge.Kontext) -> None:
    """Kalender und Wetter zusammen: Das Wetter soll alle Tage abdecken, die im Kalender gefragt waren."""
    heute = kontext.heute
    kalender = [w for w in z.werkzeuge if w.ok and w.name == "calendar_get"]
    wetter = [w for w in z.werkzeuge if w.ok and w.name == "weather"]
    if not kalender or not wetter or len({str(w.argumente.get("city") or "").strip().lower() for w in wetter}) > 1:
        return
    grenze = heute + timedelta(days=VORHERSAGE_TAGE)
    noetig = {t for t in _tage(str(kalender[-1].argumente.get("zeitraum") or "nächste 14 Tage"), heute) if heute <= t <= grenze}
    da = set().union(*(_tage(str(w.argumente.get("zeitraum") or "heute"), heute) for w in wetter))
    if len(noetig) < 2 or noetig <= da:
        return
    alle = noetig | {t for t in da if heute <= t <= grenze}
    zeitraum = f"{min(alle):%d.%m.%Y} bis {max(alle):%d.%m.%Y}"
    neu = await werkzeuge.ausfuehren("weather", {"city": wetter[-1].argumente.get("city") or "", "zeitraum": zeitraum}, kontext)
    if neu.ok:
        z.werkzeuge = [w for w in z.werkzeuge if w not in wetter] + [neu]
        z.eingriff("werkzeuge.wetter_ergaenzt", f"{len(da & noetig)} von {len(noetig)} Tagen", zeitraum)


async def ausfuehren(z: Zustand, modell: Sprachmodell, config: Config) -> None:
    if z.analyse is None or not z.analyse.tools:
        return
    schritt = Schritt("werkzeuge")
    z.schritte.append(schritt)
    verlangt = [t for t in z.analyse.tools if werkzeuge.holen(t)]
    if verlangt != z.analyse.tools:
        z.eingriff("werkzeuge.nicht_verfuegbar", z.analyse.tools, verlangt)
    if not verlangt:
        return

    kontext = werkzeuge.Kontext(jetzt=z.zeit, config=config, heimatort=z.heimatort)
    msgs = nachrichten(z)
    tools = werkzeuge.schemas(verlangt)
    erfuellt: set[str] = set()
    gesehen: set[str] = set()
    wahl = "required"

    for runde in range(config.pipeline.max_tools + 1):
        try:
            ws = config.werkzeugstufe
            a = await modell.chat(msgs, tools=tools, tool_choice=wahl, temperatur=ws.temperatur,
                                  max_tokens=ws.max_tokens, denken=None if ws.denken == "aus" else ws.denken,
                                  zeitlimit=config.analyse.zeitlimit)
        except DienstFehler as e:
            schritt.fehler = e.meldung        # bisherige Ergebnisse bleiben erhalten
            break
        schritt.dauer_ms += a.dauer_s * 1000
        schritt.tokens_prompt += a.tokens_prompt
        schritt.tokens_antwort += a.tokens_antwort
        schritt.fenster = max(schritt.fenster, a.tokens_prompt + a.tokens_antwort)
        schritt.tokens_pro_s = a.tokens_pro_s

        neue = []
        for nr, aufruf in enumerate(a.tool_aufrufe):
            if aufruf.name not in verlangt:
                z.eingriff("werkzeuge.nicht_verlangt", aufruf.name, "übergangen")
                continue
            schluessel = f"{aufruf.name}:{json.dumps(aufruf.argumente, sort_keys=True)}"
            if schluessel in gesehen:
                continue
            gesehen.add(schluessel)
            ergebnis = await werkzeuge.ausfuehren(aufruf.name, aufruf.argumente, kontext)
            z.werkzeuge.append(ergebnis)
            neue.append((aufruf.id or f"aufruf{runde}_{nr}", aufruf, ergebnis))
            if ergebnis.ok:
                erfuellt.add(aufruf.name)

        if not neue:
            if runde == 0:
                schritt.fehler = f"kein Tool-Aufruf, obwohl verlangt: {a.text[:120]!r}"
            elif not erfuellt.issuperset(verlangt):
                z.eingriff("werkzeuge.korrektur_erfolglos", ", ".join(sorted(set(verlangt) - erfuellt)),
                           "derselbe oder kein Aufruf")
            break
        if erfuellt.issuperset(verlangt):
            break

        # Ergebnisse zurück ans Modell, damit es nachlegen oder korrigieren kann.
        msgs.append({"role": "assistant", "content": a.text or "",
                     "tool_calls": [{"id": i, "type": "function",
                                     "function": {"name": auf.name, "arguments": json.dumps(auf.argumente, ensure_ascii=False)}}
                                    for i, auf, _ in neue]})
        for i, _, erg in neue:
            msgs.append({"role": "tool", "tool_call_id": i, "content": erg.text})
        hatte_fehler = any(not erg.ok for _, _, erg in neue)
        if hatte_fehler:
            z.eingriff("werkzeuge.korrekturrunde", "Fehler im Tool-Ergebnis", f"Runde {runde + 2}")
        wahl = "required" if hatte_fehler else "auto"

    if regeln.aktiv(config, "werkzeuge.wetter_ergaenzt"):
        await _wetter_ergaenzen(z, kontext)
