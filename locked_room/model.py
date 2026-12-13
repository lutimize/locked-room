"""Minimal client for a local llama.cpp server (OpenAI-compatible chat endpoint)."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

BASE_URL = os.environ.get("LOCKED_ROOM_LLM", "http://127.0.0.1:8097")
MODEL = os.environ.get("LOCKED_ROOM_MODEL", "mistralai/ministral-3b-2512")  # the name hosted providers list it under


class ModelError(Exception):
    """The model server refused or failed the request. Carries the server's own words."""


def chat(messages: list, tools: list, seed: int, one_call: bool = False, max_tokens: int = 200) -> dict:
    body = {"model": MODEL, "messages": messages, "tools": tools, "temperature": 0.2, "seed": seed,
            "max_tokens": max_tokens, "cache_prompt": True}
    if one_call:
        body["parallel_tool_calls"] = False
    req = urllib.request.Request(BASE_URL + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise ModelError(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:500]}") from e
    choice, usage = data["choices"][0], data["usage"]
    message = {"role": "assistant", "content": choice["message"].get("content") or ""}
    if choice["message"].get("tool_calls"):
        calls = choice["message"]["tool_calls"]
        message["tool_calls"] = calls[:1] if one_call else calls
    return {
        "model": MODEL,
        "message": message,
        "finish_reason": choice["finish_reason"],
        "usage": {"input": usage["prompt_tokens"], "output": usage["completion_tokens"],
                  "cached": (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)},
    }
