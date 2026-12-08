"""Groq (console.groq.com) through its OpenAI-compatible API. One provider only. No key means template mode."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from openai import OpenAI

from app.config import get_settings


@dataclass(frozen=True)
class Provider:
    name: str
    client: OpenAI
    model: str


def providers() -> list[Provider]:
    """Zero or one provider: Groq, when GROQ_API_KEY is set."""
    s = get_settings()
    if s.groq_api_key and s.groq_base_url and s.groq_model:
        return [Provider("groq", OpenAI(api_key=s.groq_api_key, base_url=s.groq_base_url, timeout=25), s.groq_model)]
    return []


def llm_status() -> str:
    return "live" if providers() else "template"


def chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> tuple[Any, str]:
    """Call Groq. Raises RuntimeError on any failure (timeout, 429, 5xx, auth) so callers fall back to template mode."""
    ps = providers()
    if not ps:
        raise RuntimeError("Groq is not configured (GROQ_API_KEY)")
    p = ps[0]
    try:
        kwargs: dict[str, Any] = {"model": p.model, "messages": messages, "temperature": 0, "max_tokens": 800}
        if tools:
            kwargs["tools"] = tools
        resp = p.client.chat.completions.create(**kwargs)
        return resp.choices[0].message, p.name
    except Exception as e:
        raise RuntimeError(f"Groq call failed: {type(e).__name__}") from e