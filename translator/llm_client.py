"""Client Ollama local : sortie JSON contrainte par schéma, jetons et latence mesurés."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional, Protocol


class LLMError(RuntimeError):
    """Le modèle n'a pas répondu (service arrêté, délai dépassé, réponse illisible)."""


@dataclass
class LLMReply:
    content: str
    tokens: int
    latency_ms: int
    model: str


class LLMClient(Protocol):
    model: str

    def chat(self, messages: list[dict[str, str]], schema: dict[str, Any], seed: int = 42) -> LLMReply: ...


class OllamaClient:
    """Appel à l'API /api/chat d'Ollama, sans dépendance externe."""

    def __init__(
        self,
        model: Optional[str] = None,
        host: Optional[str] = None,
        temperature: Optional[float] = None,
        timeout_s: float = 120.0,
    ) -> None:
        self.model = model or os.environ.get("LLM_MODEL", "qwen2.5-coder:7b")
        self.host = (host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")
        self.temperature = (
            temperature if temperature is not None else float(os.environ.get("LLM_TEMPERATURE", "0.2"))
        )
        self.timeout_s = timeout_s

    def chat(self, messages: list[dict[str, str]], schema: dict[str, Any], seed: int = 42) -> LLMReply:
        body = {
            "model": self.model,
            "messages": messages,
            "format": schema,
            "stream": False,
            "options": {"temperature": self.temperature, "seed": seed},
        }
        req = urllib.request.Request(
            f"{self.host}/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        start = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise LLMError(f"Ollama injoignable ou réponse illisible : {exc}") from exc
        latency = int((time.perf_counter() - start) * 1000)
        content = data.get("message", {}).get("content", "")
        tokens = int(data.get("prompt_eval_count", 0)) + int(data.get("eval_count", 0))
        return LLMReply(content=content, tokens=tokens, latency_ms=latency, model=self.model)
