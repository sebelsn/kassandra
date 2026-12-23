"""Nachgebaute Dienste für Tests: antworten wie llama-server, der NPU-Embedding-Server und der Reranker.

Sie liefern feste, plausible Antworten, damit Kassandra ohne echte Modelle getestet werden kann.
Auch von Hand startbar:  python tests/attrappen.py /tmp/attrappen   (Sockets llm.sock, npu.sock)
"""

from __future__ import annotations

import asyncio
import base64
import json
import sys
from pathlib import Path

import numpy as np
from aiohttp import web

N_CTX = 16384


def llm_app(denken_ignorieren: bool = False, schema_ignorieren: bool = False) -> web.Application:
    app = web.Application()

    async def health(_):
        return web.json_response({"status": "ok"})

    async def models(_):
        return web.json_response({"object": "list", "data": [{"id": "bienenelfe-1.1", "object": "model"}]})

    async def props(_):
        return web.json_response({"default_generation_settings": {"n_ctx": N_CTX}, "total_slots": 1})

    async def tokenize(req):
        d = await req.json()
        return web.json_response({"tokens": list(range(len(d.get("content", "").split())))})

    async def chat(req):
        d = await req.json()
        frage = d["messages"][-1]["content"]
        denken = (d.get("chat_template_kwargs") or {}).get("enable_thinking", False) or denken_ignorieren
        nachricht: dict = {"role": "assistant", "content": ""}
        ende = "stop"
        rf = d.get("response_format") or {}
        if rf.get("type") == "json_schema" and not schema_ignorieren:
            schema = rf["json_schema"]["schema"]
            werte = {}
            for name, s in schema.get("properties", {}).items():
                if s.get("type") == "array":
                    eintrag = s.get("items", {})
                    werte[name] = [eintrag["enum"][0]] if "enum" in eintrag else ["x"]
                else:
                    werte[name] = s["enum"][-1] if "enum" in s else (7 if s.get("type") == "integer" else "x")
            nachricht["content"] = json.dumps(werte)
        elif rf:
            nachricht["content"] = '```json\n{"typ": "AUSSAGE", "zahl": 7, "extra": 1}\n```'
        elif d.get("tools"):
            name = d["tools"][0]["function"]["name"]
            argumente = {"date_diff": {"date1": "2026-12-24", "date2": None},
                         "execute_python": {"code": "answer = 23 * 17"}}.get(name, {"stadt": "Berlin"})
            nachricht["tool_calls"] = [{"id": "t1", "type": "function",
                                        "function": {"name": name, "arguments": json.dumps(argumente)}}]
            ende = "tool_calls"
        elif "17 mal 23" in frage:
            nachricht["content"] = "391"
        else:
            nachricht["content"] = "Hallo"
        if denken:
            nachricht["reasoning_content"] = "Ich überlege kurz."
        return web.json_response({
            "choices": [{"index": 0, "message": nachricht, "finish_reason": ende}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            "timings": {"predicted_per_second": 42.0}})

    app.router.add_get("/health", health)
    app.router.add_get("/v1/models", models)
    app.router.add_get("/props", props)
    app.router.add_post("/tokenize", tokenize)
    app.router.add_post("/v1/chat/completions", chat)
    return app


def _vektor(text: str, dim: int = 1024) -> list[float]:
    # Gleiche Themenwörter -> ähnliche Vektoren. Grob, aber genug für den Plausibilitätstest.
    v = np.zeros(dim)
    for wort in text.lower().replace(".", "").split():
        stamm = "hund" if wort in ("hund", "bellt", "kläfft") else wort
        v[hash(stamm) % dim] += 1.0
    n = np.linalg.norm(v) or 1.0
    return (v / n).tolist()


def npu_app(ohne_colbert: bool = False) -> web.Application:
    app = web.Application()

    async def embeddings(req):
        d = await req.json()
        return web.json_response({"data": [{"index": i, "embedding": _vektor(t)} for i, t in enumerate(d["input"])]})

    async def colbert(req):
        d = await req.json()
        daten = []
        for i, t in enumerate(d["input"]):
            m = np.ones((len(t.split()) + 2, 1024), dtype=np.float16)
            daten.append({"index": i, "shape": list(m.shape), "dtype": "float16",
                          "data": base64.b64encode(m.tobytes()).decode()})
        return web.json_response({"data": daten})

    async def score(req):
        d = await req.json()
        frage = set(d["text_1"].lower().split())
        werte = [len(frage & set(t.lower().replace(".", "").split())) / 5 for t in d["text_2"]]
        return web.json_response({"data": [{"index": i, "score": w} for i, w in enumerate(werte)]})

    async def languagetool(req):
        # Wie LanguageTool /v2/check: meldet „einen Häuser“ als Kongruenzfehler
        d = await req.post()
        text = d["text"]
        treffer = []
        if (i := text.find("einen Häuser")) >= 0:
            treffer.append({"message": "Möglicherweise passen Artikel und Nomen nicht zusammen.", "offset": i,
                            "length": 12, "replacements": [{"value": "ein Haus"}],
                            "rule": {"id": "DE_AGREEMENT", "category": {"id": "GRAMMAR"}}})
        return web.json_response({"software": {"version": "6.5"}, "matches": treffer})

    app.router.add_post("/v1/embeddings", embeddings)
    app.router.add_post("/v2/check", languagetool)
    if not ohne_colbert:
        app.router.add_post("/v1/embeddings/colbert", colbert)
    app.router.add_post("/v1/score", score)
    return app


async def starten(app: web.Application, socket: str) -> web.AppRunner:
    runner = web.AppRunner(app)
    await runner.setup()
    await web.UnixSite(runner, socket).start()
    return runner


async def _main(ordner: str):
    Path(ordner).mkdir(parents=True, exist_ok=True)
    await starten(llm_app(), f"{ordner}/llm.sock")
    await starten(npu_app(), f"{ordner}/npu.sock")
    print(f"Attrappen laufen: {ordner}/llm.sock, {ordner}/npu.sock (Strg+C beendet)")
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/attrappen"))
