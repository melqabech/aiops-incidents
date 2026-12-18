"""Modèles de langage interchangeables.

- `LlamaCppLLM` : modèle open source local au format GGUF (Qwen 2.5 Instruct par défaut),
  exécuté sur CPU par llama.cpp. Aucune donnée ne sort de la machine.
- `OllamaLLM` : même usage via un serveur Ollama (ex. sur le poste de l'utilisateur).
- `GeminiLLM` : API Google (clé dans la variable d'environnement GEMINI_API_KEY).
Tous exposent `chat(messages, max_tokens) -> str`.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

DEFAULT_GGUF = os.environ.get("AIOPS_GGUF", "models/llm/qwen2.5-3b-instruct-q4_k_m.gguf")


class LlamaCppLLM:
    def __init__(self, model_path: str = DEFAULT_GGUF, n_ctx: int = 4096, n_threads: int | None = None, seed: int = 0):
        from llama_cpp import Llama
        self.name = Path(model_path).stem
        self._llm = Llama(model_path=str(model_path), n_ctx=n_ctx, n_threads=n_threads or os.cpu_count(),
                          seed=seed, verbose=False)

    def chat(self, messages: list[dict], max_tokens: int = 400, json_mode: bool = True) -> str:
        kw = {"response_format": {"type": "json_object"}} if json_mode else {}
        out = self._llm.create_chat_completion(messages=messages, max_tokens=max_tokens, temperature=0.0, **kw)
        return out["choices"][0]["message"]["content"]


class OllamaLLM:
    def __init__(self, model: str = "qwen2.5:3b", host: str = "http://localhost:11434"):
        self.name, self.host = model, host

    def chat(self, messages: list[dict], max_tokens: int = 400, json_mode: bool = True) -> str:
        import httpx
        body = {"model": self.name, "messages": messages, "stream": False,
                "options": {"temperature": 0, "num_predict": max_tokens}}
        if json_mode:
            body["format"] = "json"
        r = httpx.post(f"{self.host}/api/chat", json=body, timeout=600)
        r.raise_for_status()
        return r.json()["message"]["content"]


class GeminiLLM:
    def __init__(self, model: str = "gemini-2.5-flash", api_key: str | None = None):
        self.name = model
        self.key = api_key or os.environ["GEMINI_API_KEY"]

    def chat(self, messages: list[dict], max_tokens: int = 400, json_mode: bool = True) -> str:
        import httpx
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
                    for m in messages if m["role"] != "system"]
        body = {"contents": contents, "systemInstruction": {"parts": [{"text": system}]},
                "generationConfig": {"temperature": 0, "maxOutputTokens": max_tokens}}
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.name}:generateContent"
        r = httpx.post(url, params={"key": self.key}, json=body, timeout=120)
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def parse_json(text: str) -> dict:
    """Extrait le premier objet JSON d'une réponse (tolère du texte autour)."""
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
    return {}


def timed_chat(llm, messages, **kw) -> tuple[str, float]:
    st = time.time()
    out = llm.chat(messages, **kw)
    return out, time.time() - st
