"""Zugang zum Sprachmodell über die OpenAI-kompatible Schnittstelle von llama.cpp oder vLLM.

Die Pipeline ruft nur chat() auf und beschreibt, was sie will (JSON-Schema, Tools, Denken, Sampling).
Wie das beim jeweiligen Server heißt, regelt _anfrage_bauen(). Sonst weiß niemand in Kassandra,
welcher Server oder welches Modell dahintersteckt.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import Sprachmodell as SprachmodellConfig
from .verbindung import DienstFehler, Verbindung

DENKSTUFEN = ("low", "medium", "high")


@dataclass
class ToolAufruf:
    name: str
    argumente: dict
    id: str = ""


@dataclass
class Antwort:
    text: str = ""
    denken: str = ""                       # Denkprozess des Modells, falls der Server ihn liefert
    tool_aufrufe: list[ToolAufruf] = field(default_factory=list)
    ende: str = ""                         # stop | length | tool_calls
    tokens_prompt: int = 0
    tokens_antwort: int = 0
    dauer_s: float = 0.0
    tokens_pro_s: float | None = None      # Generierungsgeschwindigkeit, falls der Server sie meldet
    roh: dict = field(default_factory=dict, repr=False)

    @property
    def abgeschnitten(self) -> bool:
        return self.ende == "length"

    def json(self) -> Any:
        """Antworttext als JSON. Entfernt Codeblock-Zäune. Wirft ValueError, wenn es kein JSON ist."""
        t = self.text.strip()
        zaun = re.match(r"^```(?:json)?\s*(.*?)\s*```$", t, re.S)
        if zaun:
            t = zaun.group(1)
        try:
            return json.loads(t)
        except json.JSONDecodeError as e:
            raise ValueError(f"Antwort ist kein gültiges JSON ({e.msg} an Stelle {e.pos})") from None


class Sprachmodell:
    def __init__(self, config: SprachmodellConfig):
        self.config = config
        self.verbindung = Verbindung("Sprachmodell", config.adresse, config.zeitlimit)

    async def schliessen(self):
        await self.verbindung.schliessen()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.schliessen()

    # --- Chat ---------------------------------------------------------------------------

    async def chat(self, nachrichten: list[dict], *,
                   json_schema: dict | None = None, schema_name: str = "antwort",
                   tools: list[dict] | None = None, tool_choice: str | dict | None = None,
                   denken: str | None = None,
                   max_tokens: int | None = None, temperatur: float | None = None,
                   top_p: float | None = None, top_k: int | None = None, min_p: float | None = None,
                   wiederholungsstrafe: float | None = None, frequenzstrafe: float | None = None,
                   zeitlimit: float | None = None) -> Antwort:
        """Eine Anfrage an das Modell.

        denken: None = aus, sonst "low", "medium" oder "high".
        Nicht gesetzte Sampling-Werte bleiben beim Standard des Servers bzw. der Modellempfehlung.
        """
        anfrage = self._anfrage_bauen(nachrichten, json_schema, schema_name, tools, tool_choice, denken,
                                      max_tokens, temperatur, top_p, top_k, min_p,
                                      wiederholungsstrafe, frequenzstrafe)
        start = time.monotonic()
        roh = await self.verbindung.post("/v1/chat/completions", anfrage, zeitlimit=zeitlimit)
        return _antwort_lesen(roh, time.monotonic() - start)

    def _anfrage_bauen(self, nachrichten, json_schema, schema_name, tools, tool_choice, denken,
                       max_tokens, temperatur, top_p, top_k, min_p,
                       wiederholungsstrafe, frequenzstrafe) -> dict:
        if denken is not None and denken not in DENKSTUFEN:
            raise ValueError(f"denken muss None oder eines von {DENKSTUFEN} sein, nicht {denken!r}")
        a: dict[str, Any] = {"model": self.config.modell, "messages": nachrichten, "stream": False}
        if max_tokens is not None:
            a["max_tokens"] = max_tokens
        for schluessel, wert in (("temperature", temperatur), ("top_p", top_p), ("top_k", top_k),
                                 ("min_p", min_p), ("frequency_penalty", frequenzstrafe)):
            if wert is not None:
                a[schluessel] = wert
        if wiederholungsstrafe is not None:
            a["repeat_penalty" if self.config.server == "llamacpp" else "repetition_penalty"] = wiederholungsstrafe
        if json_schema is not None:
            # OpenAI-Standardform; llama.cpp und vLLM verstehen beide genau diese Form.
            a["response_format"] = {"type": "json_schema",
                                    "json_schema": {"name": schema_name, "schema": json_schema, "strict": True}}
        if tools:
            a["tools"] = tools
            if tool_choice is not None:
                a["tool_choice"] = tool_choice
        # Denken ausdrücklich bei jeder Anfrage setzen, unabhängig von den Startparametern des Servers.
        a["chat_template_kwargs"] = ({"enable_thinking": True, "reasoning_effort": denken} if denken
                                     else {"enable_thinking": False})
        return a

    # --- Auskunft über den Server -------------------------------------------------------

    async def bereit(self) -> bool:
        """True, wenn der Server antwortet und das Modell geladen ist."""
        try:
            await self.verbindung.get("/health", zeitlimit=10)
            return True
        except DienstFehler as e:
            if e.status == 503:
                return False
            raise

    async def modelle(self) -> list[str]:
        roh = await self.verbindung.get("/v1/models", zeitlimit=10)
        return [m.get("id", "") for m in (roh or {}).get("data", []) if isinstance(m, dict)]

    async def kontext_server(self) -> int | None:
        """Kontextlänge pro Anfrage, wie der Server sie meldet (None, wenn er es nicht verrät)."""
        if self.config.server == "llamacpp":
            try:
                props = await self.verbindung.get("/props", zeitlimit=10)
                n = (props or {}).get("default_generation_settings", {}).get("n_ctx")
                return int(n) if n else None
            except DienstFehler:
                return None
        roh = await self.verbindung.get("/v1/models", zeitlimit=10)
        for m in (roh or {}).get("data", []):
            if m.get("id") == self.config.modell and m.get("max_model_len"):
                return int(m["max_model_len"])
        return None

    async def tokens_zaehlen(self, text: str) -> int:
        """Anzahl Tokens eines Textes, gezählt vom Tokenizer des Servers."""
        if self.config.server == "llamacpp":
            roh = await self.verbindung.post("/tokenize", {"content": text}, zeitlimit=10)
            return len((roh or {}).get("tokens", []))
        roh = await self.verbindung.post("/tokenize", {"model": self.config.modell, "prompt": text}, zeitlimit=10)
        return int((roh or {}).get("count", 0))


# --- Antwort lesen ------------------------------------------------------------------------

_TOOL_CALL_TEXT = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_THINK_TEXT = re.compile(r"^\s*<think>(.*?)</think>\s*", re.S)


def _antwort_lesen(roh: Any, dauer: float) -> Antwort:
    if not isinstance(roh, dict) or not roh.get("choices"):
        raise DienstFehler("Sprachmodell", f"unerwartete Antwort ohne 'choices': {str(roh)[:200]}")
    wahl = roh["choices"][0]
    nachricht = wahl.get("message") or {}
    text = nachricht.get("content") or ""
    denken = nachricht.get("reasoning_content") or ""

    # Manche Vorlagen liefern das Denken als <think>…</think> im Text statt getrennt.
    if not denken:
        m = _THINK_TEXT.match(text)
        if m:
            denken, text = m.group(1).strip(), text[m.end():]

    aufrufe = []
    for tc in nachricht.get("tool_calls") or []:
        fn = tc.get("function") or {}
        aufrufe.append(ToolAufruf(fn.get("name", ""), _argumente(fn.get("arguments")), tc.get("id", "")))
    # Rückfall: Hermes-Format im Text, wenn der Server die Aufrufe nicht selbst erkannt hat.
    if not aufrufe and "<tool_call>" in text:
        for teil in _TOOL_CALL_TEXT.findall(text):
            try:
                d = json.loads(teil)
                aufrufe.append(ToolAufruf(d.get("name", ""), _argumente(d.get("arguments"))))
            except json.JSONDecodeError:
                continue
        if aufrufe:
            text = _TOOL_CALL_TEXT.sub("", text).strip()

    nutzung = roh.get("usage") or {}
    zeiten = roh.get("timings") or {}       # nur llama.cpp
    return Antwort(text=text.strip(), denken=denken.strip(), tool_aufrufe=aufrufe,
                   ende=wahl.get("finish_reason") or "",
                   tokens_prompt=int(nutzung.get("prompt_tokens") or 0),
                   tokens_antwort=int(nutzung.get("completion_tokens") or 0),
                   dauer_s=dauer, tokens_pro_s=zeiten.get("predicted_per_second"), roh=roh)


def _argumente(arg) -> dict:
    if isinstance(arg, dict):
        return arg
    if isinstance(arg, str) and arg.strip():
        try:
            d = json.loads(arg)
            return d if isinstance(d, dict) else {"_wert": d}
        except json.JSONDecodeError:
            return {"_roh": arg}
    return {}
