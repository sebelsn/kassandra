"""Der Baum in docs/projektstruktur.md nennt genau die Dateien, die es in kassandra/ gibt."""

from __future__ import annotations

import re
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent


def test_baum_passt_zum_code():
    baum = (WURZEL / "docs" / "projektstruktur.md").read_text(encoding="utf-8").split("```")[1]
    ordner, genannt = "", []
    for zeile in baum.splitlines():
        if m := re.match(r"│   [├└]── (\w+)/", zeile):
            ordner = m[1] + "/"
        elif m := re.match(r"│   (.{0,4})[├└]── (\w+\.py)", zeile):
            genannt.append((ordner if m[1] else "") + m[2])
    code = WURZEL / "kassandra"
    echte = [str(f.relative_to(code)) for f in code.rglob("*.py") if f.name != "__init__.py" and not f.name.startswith("._")]
    assert sorted(genannt) == sorted(echte)
