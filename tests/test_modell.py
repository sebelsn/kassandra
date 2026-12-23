import json

import pytest

from kassandra import config
from kassandra.modell.embedding import Embedding
from kassandra.modell.reranker import Reranker
from kassandra.modell.sprachmodell import Sprachmodell, _antwort_lesen
from kassandra.modell.verbindung import DienstFehler
from attrappen import llm_app, npu_app, starten


@pytest.fixture
async def dienste(ordner):
    a = await starten(llm_app(), f"{ordner}/llm.sock")
    b = await starten(npu_app(), f"{ordner}/npu.sock")
    yield ordner
    await a.cleanup()
    await b.cleanup()


def _lm(ordner, server="llamacpp"):
    return Sprachmodell(config.Sprachmodell(adresse=f"unix://{ordner}/llm.sock", modell="bienenelfe-1.1",
                                            server=server))


async def test_chat_und_anfrageform(dienste):
    async with _lm(dienste) as m:
        a = await m.chat([{"role": "user", "content": "Hallo?"}], max_tokens=5, wiederholungsstrafe=1.1)
        assert a.text == "Hallo" and a.tokens_pro_s == 42.0 and not a.denken
        anfrage = m._anfrage_bauen([], {"type": "object"}, "x", None, None, "low",
                                   None, None, None, None, None, 1.1, None)
        assert anfrage["repeat_penalty"] == 1.1
        assert anfrage["response_format"]["json_schema"]["schema"] == {"type": "object"}
        assert anfrage["chat_template_kwargs"] == {"enable_thinking": True, "reasoning_effort": "low"}
    assert "repetition_penalty" in _lm(dienste, "vllm")._anfrage_bauen(
        [], None, "x", None, None, None, None, None, None, None, None, 1.1, None)


async def test_json_tools_denken(dienste):
    async with _lm(dienste) as m:
        schema = {"type": "object", "properties": {"typ": {"type": "string", "enum": ["a", "b"]}}}
        assert (await m.chat([{"role": "user", "content": "x"}], json_schema=schema)).json() == {"typ": "b"}
        t = {"type": "function", "function": {"name": "uhrzeit", "parameters": {"type": "object"}}}
        a = await m.chat([{"role": "user", "content": "x"}], tools=[t])
        assert a.tool_aufrufe[0].name == "uhrzeit" and a.tool_aufrufe[0].argumente == {"stadt": "Berlin"}
        a = await m.chat([{"role": "user", "content": "17 mal 23"}], denken="medium")
        assert a.denken and a.text == "391"
        with pytest.raises(ValueError):
            await m.chat([], denken="sehr")


async def test_serverauskunft(dienste):
    async with _lm(dienste) as m:
        assert await m.bereit()
        assert await m.modelle() == ["bienenelfe-1.1"]
        assert await m.kontext_server() == 16384
        assert await m.tokens_zaehlen("eins zwei drei") == 3


def test_antwort_lesen_rueckfaelle():
    roh = {"choices": [{"message": {"content": '<think>hm</think>Text <tool_call>{"name": "w", "arguments": {"a": 1}}</tool_call>'},
                        "finish_reason": "length"}]}
    a = _antwort_lesen(roh, 1.0)
    assert a.denken == "hm" and a.text == "Text" and a.tool_aufrufe[0].argumente == {"a": 1}
    assert a.abgeschnitten
    assert _antwort_lesen({"choices": [{"message": {"content": '```json\n{"x": 1}\n```'}}]}, 0).json() == {"x": 1}


async def test_embedding_und_reranker(dienste):
    async with Embedding(config.Embedding(adresse=f"unix://{dienste}/npu.sock", modell="bge-m3")) as e:
        v = await e.dicht(["a b", "c"])
        assert len(v) == 2 and e.dimension == 1024
        m = await e.colbert(["ein zwei drei"])
        assert m[0].shape == (5, 1024)
    async with Reranker(config.Reranker(adresse=f"unix://{dienste}/npu.sock")) as r:
        s = await r.sortieren("hoch berg", ["kartoffel", "der berg ist hoch"])
        assert s[0][1] == 1


async def test_verstaendliche_fehler(ordner):
    m = Sprachmodell(config.Sprachmodell(adresse=f"unix://{ordner}/fehlt.sock", modell="x"))
    with pytest.raises(DienstFehler) as e:
        await m.chat([{"role": "user", "content": "x"}])
    assert "kein Socket" in e.value.meldung and "läuft der Dienst" in e.value.meldung
    await m.schliessen()
    m = Sprachmodell(config.Sprachmodell(adresse="http://127.0.0.1:1", modell="x"))
    with pytest.raises(DienstFehler) as e:
        await m.chat([{"role": "user", "content": "x"}])
    assert "abgelehnt" in e.value.meldung
    await m.schliessen()


async def test_404_meldung(ordner):
    a = await starten(npu_app(ohne_colbert=True), f"{ordner}/npu.sock")
    try:
        async with Embedding(config.Embedding(adresse=f"unix://{ordner}/npu.sock")) as e:
            with pytest.raises(DienstFehler) as f:
                await e.colbert(["x"])
            assert "404" in f.value.meldung
    finally:
        await a.cleanup()


async def test_socket_ohne_rechte(ordner):
    import os
    gesperrt = ordner / "gesperrt"
    gesperrt.mkdir()
    (gesperrt / "llm.sock").touch()
    os.chmod(gesperrt, 0o000)
    try:
        if os.access(gesperrt, os.X_OK):      # als root greifen Rechte nicht – Test dann sinnlos
            pytest.skip("läuft als root")
        m = Sprachmodell(config.Sprachmodell(adresse=f"unix://{gesperrt}/llm.sock", modell="x"))
        with pytest.raises(DienstFehler) as e:
            await m.chat([{"role": "user", "content": "x"}])
        assert "kein Zugriff auf den Ordner" in e.value.meldung
        await m.schliessen()
    finally:
        os.chmod(gesperrt, 0o755)


async def test_verbindung_wiederholt_nach_geschlossener_verbindung(monkeypatch):
    import aiohttp
    from kassandra.modell.verbindung import Verbindung
    v = Verbindung("Test", "http://localhost:1")
    aufrufe = []

    async def einmal(*a):
        aufrufe.append(1)
        if len(aufrufe) == 1:
            raise aiohttp.ClientOSError(32, "Broken pipe")
        return {"ok": True}
    monkeypatch.setattr(v, "_einmal", einmal)
    assert await v.post("/x", {}) == {"ok": True} and len(aufrufe) == 2
