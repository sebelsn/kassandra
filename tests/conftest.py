import tempfile
from pathlib import Path

import pytest

GUELTIG = """
[mail]
adresse = "k@example.de"
imap_server = "imap.example.de"
erlaubt = ["Ich@Example.de"]
absender_pruefung = "streng"
pruefserver = "mx.example.de"

[sprachmodell]
adresse = "unix://{ordner}/llm.sock"
modell = "bienenelfe-1.1"
kontext = 8192

[embedding]
adresse = "unix://{ordner}/npu.sock"
modell = "bge-m3-npu"

[reranker]
adresse = "unix://{ordner}/npu.sock"
modell = "bge-reranker-v2-m3-gpu"

[grammatik]
adresse = "unix://{ordner}/npu.sock"
"""


@pytest.fixture
def ordner():
    # Unix-Socket-Pfade dürfen nicht zu lang sein, deshalb ein kurzer Ordner unter /tmp.
    return Path(tempfile.mkdtemp(prefix="kas", dir="/tmp"))


@pytest.fixture
def config_datei(ordner):
    def schreiben(text: str = GUELTIG, geheim: str | None = '[mail]\npasswort = "geheim"\n') -> Path:
        p = ordner / "kassandra.toml"
        p.write_text(text.format(ordner=ordner))
        if geheim is not None:
            (ordner / "geheim.toml").write_text(geheim)
        return p
    return schreiben
