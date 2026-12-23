"""Zerlegt einen Artikel in Abschnitte, die genau in das Embedding auf der NPU passen.

Die NPU rechnet mit einer festen Form von 512 Tokens: Jeder Text
wird dort auf 512 aufgefüllt, längere werden stillschweigend abgeschnitten. Davon belegen Anfangs- und Endzeichen
zwei. Ein Abschnitt darf also höchstens 510 Tokens haben – gezählt mit demselben Tokenizer wie auf dem Server
(BGE-M3). Die Rechenzeit kostet jeder Abschnitt ohnehin ganz, deshalb soll er möglichst voll sein.

Fenster in BGE-Tokens, das Ende
wird auf eine Satzgrenze zurückgezogen, solange der Abschnitt mindestens min_fuellung voll bleibt; der nächste
Abschnitt beginnt an einem Satzanfang und überlappt um etwa `ueberlappung`. Der Abschnittstext ist immer der
Originaltext zwischen den Grenzen (über die Offsets des Tokenizers), Umbrüche bleiben erhalten.
"""

from __future__ import annotations

import bisect
import re
from pathlib import Path

MAX_TOKENS = 510            # 512 der NPU minus Anfangs- und Endzeichen

# Satzgrenze: Satzzeichen (evtl. mit Klammer/Anführungszeichen) und Leerraum, Leerzeile oder Zeilenumbruch.
# Gemeint ist die Position des NÄCHSTEN Satzes.
_SATZ = re.compile(r"""(?:[.!?]["')\]\u00bb\u201c]*[ \t]+(?=\S)|\n{2,}|\n(?=\S))""")


def tokenizer_laden(pfad: str):
    """BGE-M3-Tokenizer aus tokenizer.json (Datei oder Modellordner). Braucht das Paket tokenizers < 1.0:
    Version 1.0 liefert keine Textpositionen (offsets) mehr, die das Schneiden an Satzgrenzen braucht."""
    import tokenizers
    p = Path(pfad).expanduser()
    if p.is_dir():
        p = p / "tokenizer.json"
    t = tokenizers.Tokenizer.from_file(str(p))
    if not hasattr(t, "encode"):
        raise RuntimeError(f"Paket tokenizers {tokenizers.__version__} liefert keine Textpositionen mehr – "
                           "pip install 'tokenizers<1' (oder pip install -e '.[kiwix]' erneut)")
    return t


class Zerleger:
    def __init__(self, tokenizer, tokens: int = 500, ueberlappung: float = 0.2, min_fuellung: float = 0.7):
        self.tokenizer = tokenizer
        self.tokens = min(tokens, MAX_TOKENS)
        self.ueberlappung = ueberlappung
        self.min_fuellung = min_fuellung

    def zaehlen(self, text: str) -> int:
        return len(self.tokenizer.encode(text, add_special_tokens=False).offsets)

    def zerlegen(self, text: str) -> list[str]:
        offs = self.tokenizer.encode(text, add_special_tokens=False).offsets
        n = len(offs)
        if n == 0:
            return []
        groesse = self.tokens
        anfaenge = [o[0] for o in offs]
        grenzen = sorted({k for m in _SATZ.finditer(text)
                          if 0 < (k := bisect.bisect_left(anfaenge, m.end())) < n})
        ueber = int(groesse * self.ueberlappung)
        mindest = int(groesse * self.min_fuellung)
        aus = []
        i = 0
        while i < n:
            hart = min(i + groesse, n)
            if hart >= n:
                ende = n
            else:
                lo = bisect.bisect_right(grenzen, i + mindest - 1)
                hi = bisect.bisect_right(grenzen, hart)
                ende = grenzen[hi - 1] if hi > lo else hart     # keine Satzgrenze im Bereich: hart schneiden
            stueck = text[offs[i][0]:offs[ende - 1][1]]
            if stueck.strip():
                aus.append(stueck.strip())
            if ende >= n:
                break
            ziel = ende - ueber
            k = bisect.bisect_right(grenzen, ziel) - 1
            naechster = grenzen[k] if k >= 0 and grenzen[k] > i + groesse // 4 else ziel
            i = max(naechster, i + max(1, groesse // 4))       # Mindestvorschub
        return aus
