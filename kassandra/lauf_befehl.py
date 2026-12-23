"""kassandra analyse / kassandra frage – schickt Fragen durch den bisher gebauten Teil der Schrittkette.

  kassandra analyse "Frage"         nur die Analyse-Stufe
  kassandra frage "Frage"           Analyse + Werkzeuge + Antwort (wächst mit jeder gebauten Stufe)
Beide können statt einer Frage einen Fragenkatalog laufen lassen:
  kassandra frage --fragen pruefstand/fragen/benchmark.md [--abschnitt 8,9] [--nur B1001,B1002]
Gedächtnis:
  --gespraech NAME   Turns dieses Gesprächs aus der Datenbank laden und den neuen Turn dort speichern;
                     ohne --gespraech läuft die Frage ohne Gedächtnis (nichts wird gespeichert)
  --vergessen        die gespeicherten Turns des Gesprächs vorher löschen
  --ohne-kurzfassung Kurzfassung ausschalten (zum Vergleich auf dem Prüfstand)
  --ohne-hintergrund kein Wiki-Hintergrund bei Faktenfragen ohne /kiwix! (zum Vergleich)
  --ohne-vorfilter   Nachschlagen: alle Abschnitte ins Embedding (der Stichwort-Rang steht trotzdem im Protokoll)
  --ohne-langzeit    Erinnerungen aus anderen Gesprächen ausschalten (im Katalog: Fragen ohne Kette sind je ein
                     eigenes Gespräch und können sich sonst gegenseitig „erinnern“)
  --denkstufe X      Denken der Antwortstufe für diesen Lauf, für alle Typen gleich: aus, low, medium, high
  --vorher, --thema, --wert   Gesprächsstand von Hand vorgeben (nur ohne --gespraech)
Ein Katalog läuft mit einer eigenen Datenbank im Arbeitsspeicher: Fragen einer Kette (BK, AK, PK) bilden ein
Gespräch, so wie im Betrieb. Die echte Datenbank bleibt unberührt.
Läufe über einen Katalog werden im Datenordner unter laeufe/ als JSONL gespeichert.
"""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import config as config_modul
from . import werkzeuge
from . import ablauf, regeln, wiki
from .memory.datenbank import Datenbank
from .modell import languagetool
from .modell.embedding import Embedding
from .modell.reranker import Reranker
from .modell.sprachmodell import Sprachmodell
from .pipeline import analyse, antwort, werkzeugstufe
from .pruefstand import fragen as fragen_modul
from .zustand import Gespraechsstand, Zustand


async def _stufen(z: Zustand, m: Sprachmodell, k, bis: str, db: Datenbank | None = None, reranker=None, lt=None,
                  emb=None, lex=None):
    await ablauf.beantworten(z, m, k, db, reranker, bis, languagetool=lt, embedding=emb, lexikon=lex)


def nachschlag_zeilen(z: Zustand) -> list[str]:
    """Was Nachschlagen und Wörterbuch gefunden haben, für die Ausgabe auf dem Prüfstand."""
    zeilen = []
    w = z.woerterbuch
    if w is not None:
        zeilen.append(f"Wörterbuch ({w['modus']}) nach „{w['wort']}“: "
                      + (f"„{w['titel']}“{' → Grundform ' + w['grundform'] if w['grundform'] else ''}, "
                         f"{len(w['text'])} Zeichen, {', '.join(w['abschnitte'][:6])}" if w["titel"] else w["hinweis"]))
    n = z.nachschlag
    if n is None:
        return zeilen
    zeiten = ", ".join(f"{k} {v / 1000:.1f} s" for k, v in n.zeiten_ms.items())
    art = {"explizit": "Nachschlagen", "hintergrund": "Hintergrund", "nachfrage": "Hintergrund (nur bei Nachfrage)"}
    zeilen.append(f"{art.get(n.modus, n.modus)} nach: {', '.join(n.suchbegriffe) or '–'} ({zeiten or '–'})")
    if n.gegenstaende:
        zeilen.append(f"  Gegenstände (je ein Artikel): {', '.join(n.gegenstaende)}")
    if n.frage and n.frage != z.frage:
        zeilen.append(f"  bewertet gegen: {n.frage}")
    gewaehlt = {a["titel"] for a in n.artikel}
    for g in (n.gegenstaende or [""]):
        liste = [c for c in n.kandidaten if c.get("gegenstand", "") == g]
        for c in liste[:4]:
            r2 = f" / R2 {c['runde2']:.3f} / Mittel {c['wert']:.3f}" if "runde2" in c else ""
            vor = f"{g}: " if g else ""
            zeilen.append(f"  {'→' if c['titel'] in gewaehlt else ' '} {vor}{c['titel']} ({c['weg']}, R1 {c['runde1']:.3f}{r2})")
        if len(liste) > 4:
            zeilen.append(f"    … {len(liste) - 4} weitere Kandidaten")
    for a in n.artikel:
        werte = "; ".join(f"Nr. {x['nr'] + 1}" + "".join(f" {k[0].upper()} {x[k]:.2f}" for k in ("dicht", "colbert", "bewertung")
                                                         if k in x)
                          + (f" Stichwort-Rang {x['stichwort_rang']}" if "stichwort_rang" in x else "")
                          for x in a["abschnitte"])
        zeilen.append(f"  „{a['titel']}“: Abschnitte {len(a['abschnitte'])} von {a['abschnitte_gesamt']}: {werte}")
    if n.artikel:
        zeilen.append(f"  Auszug {len(n.text)} Zeichen")
    if n.hinweis:
        zeilen.append(f"  Hinweis: {n.hinweis}")
    return zeilen


def _zeige(z: Zustand):
    for s in z.schritte:
        if s.fehler:
            print(f"  ✗ {s.stufe}: {s.fehler}")
    a = z.analyse
    if a is not None:
        for name in ("typ", "tools", "thema", "absicht", "begriffe", "gegeben", "gesucht", "unklar"):
            wert = getattr(a, name)
            print(f"  {name:9} {', '.join(wert) if isinstance(wert, list) else wert}")
    for w in z.werkzeuge:
        argumente = json.dumps(w.argumente, ensure_ascii=False)
        print(f"  → {w.name}({argumente[:200]})")
        print(f"    {'✗ ' if not w.ok else ''}{w.text}")
    for s in z.schritte:
        if not s.fehler:
            tempo = f", {s.tokens_pro_s:.0f} Tokens/s" if s.tokens_pro_s else ""
            gedacht = f", {s.denken_zeichen} Zeichen gedacht" if s.denken_zeichen else ""
            print(f"  ({s.stufe}: {s.dauer_ms / 1000:.1f} s, {s.tokens_prompt}+{s.tokens_antwort} Tokens{tempo}{gedacht})")
    for b in z.grammatik:
        print(f"  grammatik {b['regel']}: „{b['text']}“ → {' | '.join(b['vorschlaege'][:3]) or '–'}"
              f"{' (korrigiert)' if b['korrigiert'] else ''}")
    for e in z.eingriffe:
        print(f"  ! Eingriff {e.regel}: {e.vorher} → {e.nachher}")
    if z.antwort:
        print("\n" + "─" * 70 + "\n" + z.antwort + "\n" + "─" * 70)
        n = len(z.antwort.split())
        print(f"  ({n} {'Wort' if n == 1 else 'Wörter'})")
    if z.gemerkt:
        print("  Gemerkt: " + " | ".join(z.gemerkt))
    elif z.fakten_vorschlag:
        print("  würde merken ([fakten] auto = log): " + " | ".join(z.fakten_vorschlag))


async def _einzeln(k, bis, frage, vorher, thema, wert, als_json, gespraech, vergessen) -> int:
    z = Zustand(frage=frage, gespraech=gespraech, vorherige_fragen=vorher)
    if thema or wert:
        z.gespraechsstand = Gespraechsstand(thema=thema, letzter_wert=wert)
    db = Datenbank(k.memory_datei) if k.memory.aktiv else None     # Fakten gelten auch ohne --gespraech
    try:
        if db is not None:
            if vergessen and gespraech:
                print(f"  ({db.vergessen(gespraech)} Turns von „{gespraech}“ vergessen)")
        async with Sprachmodell(k.sprachmodell) as m, Reranker(k.reranker) as r, \
                languagetool.oeffnen(k.grammatik) as lt, Embedding(k.embedding) as emb, wiki.oeffnen(k) as lex:
            await _stufen(z, m, k, bis, db, r, lt, emb, lex)
    finally:
        if db is not None:
            db.close()
    if als_json:
        print(json.dumps(z.als_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"„{frage}“")
        if z.letzte_turns:
            print(f"  gedächtnis {len(z.letzte_turns)} frühere Turns von „{gespraech}“")
        if z.kurzfassung:
            print("  früher   " + z.kurzfassung.replace("\n", "\n           "))
        if z.fakten:
            print("  fakten   " + " | ".join(z.fakten))
        for e in z.erinnerungen:
            print(f"  erinnert {e['zeit'][:10]} ({e['weg']}; Ähnlichkeit Frage {e['aehnlichkeit_frage']:.2f}, "
                  f"Frage + Antwort {e['aehnlichkeit_turn']:.2f}, Reranker {e['bewertung']:.2f}): "
                  f"{e['frage'][:80]}")
        if z.heimatort:
            print(f"  wohnort  {z.heimatort}")
        for zeile in nachschlag_zeilen(z):
            print("  " + zeile)
        _zeige(z)
    return 1 if z.fehler else 0


async def _katalog(k, bis, pfad: Path, nur: str, abschnitte: str) -> int:
    liste = fragen_modul.auswaehlen(fragen_modul.lies(pfad), nur, abschnitte)
    if not liste:
        print("Keine Fragen ausgewählt.")
        return 1
    ziel = k.datenordner / "laeufe" / f"{bis}-{datetime.now():%Y%m%d-%H%M%S}-{pfad.stem}.jsonl"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    typen, tools, grammatik, fehler, dauer = Counter(), Counter(), Counter(), 0, []
    woerter: dict[str, list[int]] = {}
    zeiten: dict[str, list[float]] = {}
    with Datenbank(":memory:") as db, open(ziel, "w", encoding="utf-8") as aus:
        async with Sprachmodell(k.sprachmodell) as m, languagetool.oeffnen(k.grammatik) as lt, \
                Embedding(k.embedding) as emb, Reranker(k.reranker) as r, wiki.oeffnen(k) as lex:
            for f in liste:
                z = Zustand(frage=f.text, gespraech=f.kette or f.id)
                await _stufen(z, m, k, bis, db if k.memory.aktiv else None, r, lt=lt, emb=emb, lex=lex)
                grammatik.update(b["regel"] for b in z.grammatik)
                aus.write(json.dumps({"kennung": f.id, "abschnitt": f.abschnitt, "kette": f.kette, **z.als_dict()},
                                     ensure_ascii=False) + "\n")
                stufen = {s.stufe: s.dauer_ms for s in z.schritte
                          if s.stufe not in ("fakten_auto", "langzeit_speichern", "erinnerung_suchen")}
                parallel = max(stufen.pop("werkzeuge", 0), stufen.pop("nachschlagen", 0),
                               stufen.pop("woerterbuch", 0))                                 # laufen gleichzeitig
                gesamt = (sum(stufen.values()) + parallel) / 1000
                if z.fehler:
                    fehler += 1
                    print(f"{f.id:7} ✗ {z.fehler[0][:100]}")
                    continue
                if z.befehl or z.analyse is None:
                    print(f"{f.id:7} {'/' + z.befehl + '!' if z.befehl else '–':12} {f.text[:60]}")
                    continue
                typen[z.analyse.typ] += 1
                tools.update(z.analyse.tools or ["–"])
                dauer.append(gesamt)
                zeiten.setdefault(z.analyse.typ, []).append(gesamt)
                ergebnisse = " | ".join(w.text[:40] for w in z.werkzeuge)
                eingriff = "  !" + ",".join(e.regel for e in z.eingriffe) if z.eingriffe else ""
                print(f"{f.id:7} {z.analyse.typ:12} {','.join(z.analyse.tools) or '–':20} {gesamt:5.1f} s  "
                      f"{f.text[:45]}{('  → ' + ergebnisse) if ergebnisse else ''}{eingriff}")
                for zeile in nachschlag_zeilen(z):
                    print(f"        [{zeile.strip()}]" if zeile.startswith("  ") else f"        [{zeile}]")
                for b in z.grammatik:
                    print(f"        [Grammatik {b['regel']}: „{b['text']}“ → {' | '.join(b['vorschlaege'][:3]) or '–'}"
                          f"{' (korrigiert)' if b['korrigiert'] else ''}]")
                for e in z.erinnerungen:
                    print(f"        [Erinnerung ({e['weg']}, F {e['aehnlichkeit_frage']:.2f} / T {e['aehnlichkeit_turn']:.2f} / "
                          f"R Frage {e['bewertung_frage']:.2f} Thema {e['bewertung_thema']:.2f}): {e['frage'][:55]}]")
                for t in z.themen_neu:
                    print(f"        [Thema „{t['titel']}“ zusammengefasst aus {len(t['turns'])} Turns: "
                          f"{' | '.join(f[:30] for f in t['turns'])}]")
                if z.erinnerung_themen:
                    print("        [ähnlichste Themen: " + ", ".join(f"„{t['titel']}“ {t['aehnlichkeit']:.2f}"
                                                                for t in z.erinnerung_themen) + "]")
                if z.erinnerung_suche and z.erinnerung_suche != z.frage:
                    print(f"        [Erinnerung gesucht nach: {z.erinnerung_suche}]")
                if z.erinnerung_kandidaten and not z.erinnerungen:
                    c = z.erinnerung_kandidaten[0]
                    print(f"        [keine Erinnerung; nächste: F {c['aehnlichkeit_frage']:.2f} / T {c['aehnlichkeit_turn']:.2f}"
                          f"{', Reranker %.2f' % c['bewertung'] if 'bewertung' in c else ''}: {c['frage'][:60]}]")
                if z.fakten_vorschlag:
                    print(f"        [würde merken: {' | '.join(z.fakten_vorschlag)}]")
                if z.kurzfassung:
                    print(f"        [früher im Gespräch: {z.kurzfassung.count(chr(10)) + 1} Turns]")
                if z.antwort:
                    woerter.setdefault(z.analyse.typ, []).append(len(z.antwort.split()))
                    print(f"        „{' '.join(z.antwort.split())[:150]}…“ ({len(z.antwort.split())} Wörter)")
    print(f"\n{len(liste)} Fragen, {fehler} Fehler, Ø {sum(dauer) / max(len(dauer), 1):.1f} s pro Frage")
    print("Typen: " + ", ".join(f"{t} {n}" for t, n in typen.most_common()))
    print("Tools: " + ", ".join(f"{t} {n}" for t, n in tools.most_common()))
    if woerter:
        print("Antwortlänge (Ø Wörter je Typ): " + ", ".join(
            f"{t} {sum(n) / len(n):.0f}" for t, n in sorted(woerter.items(), key=lambda x: -len(x[1]))))
    if k.grammatik.modus != "aus" and bis != "analyse":
        print("Grammatik: " + (", ".join(f"{r} {n}" for r, n in grammatik.most_common()) or "keine Befunde"))
    if zeiten:
        print("Dauer (Ø s je Typ): " + ", ".join(
            f"{t} {sum(n) / len(n):.1f}" for t, n in sorted(zeiten.items(), key=lambda x: -len(x[1]))))
    print(f"Gespeichert: {ziel}")
    return 1 if fehler else 0


def ausfuehren(datei, bis: str, frage, vorher, thema, wert, als_json, fragen, nur, abschnitte,
               gespraech: str = "", vergessen: bool = False, ohne_kurzfassung: bool = False,
               denkstufe: str | None = None, ohne_langzeit: bool = False, ohne_vorfilter: bool = False,
               ohne_hintergrund: bool = False, ohne_regel: list[str] = ()) -> int:
    try:
        k = config_modul.lade(datei, mail_pruefen=False)
    except config_modul.ConfigFehler as e:
        for f in e.fehler:
            print(f"✗ {f}")
        return 1
    if ohne_kurzfassung:
        k.memory.kurzfassung = False
    if ohne_langzeit:
        k.memory.langzeit = False
    if ohne_vorfilter:
        k.wiki.vorfilter = 0
    if ohne_hintergrund:
        k.wiki.hintergrund = False
    if falsch := set(ohne_regel) - regeln.abschaltbar():
        print(f"✗ Nicht abschaltbar oder unbekannt: {', '.join(sorted(falsch))}. Übersicht: kassandra regeln")
        return 2
    k.regeln.aus = [*k.regeln.aus, *ohne_regel]
    if denkstufe:                # gilt für alle Typen
        k.antwort.denken, k.antwort.denken_je_typ = denkstufe, {}
    if fragen:
        return asyncio.run(_katalog(k, bis, Path(fragen), nur, abschnitte))
    if not frage:
        print("Bitte eine Frage angeben oder --fragen <datei>.")
        return 2
    return asyncio.run(_einzeln(k, bis, frage, vorher, thema, wert, als_json, gespraech, vergessen))
