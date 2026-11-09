"""Step 1 - the model call.

Every buyer brings their own API key. Claude goes through Anthropic's native SDK;
the rest go through any OpenAI-compatible endpoint (Groq free tier, OpenAI,
OpenRouter, a local Ollama).
"""

from __future__ import annotations

from dataclasses import dataclass

import anthropic
from openai import OpenAI

from .backends import Backend, ClaudeBackend, OpenAICompatBackend

PROVIDERS: dict[str, dict[str, str]] = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "model": "openai/gpt-oss-120b",
        "key_env": "GROQ_API_KEY",
    },
    "claude": {
        "base_url": "",
        "model": "claude-sonnet-5-5",
        "key_env": "ANTHROPIC_API_KEY",
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4.1-mini",
        "key_env": "OPENAI_API_KEY",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": "openai/gpt-oss-120b",
        "key_env": "OPENROUTER_API_KEY",
    },
    "ollama": {
        "base_url": "http://localhost:11434/v1",
        "model": "qwen3:8b",
        "key_env": "",
    },
}


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    api_key: str
    model: str | None = None

    @property
    def resolved_model(self) -> str:
        return self.model or PROVIDERS[self.provider]["model"]


def make_backend(cfg: LLMConfig) -> Backend:
    if cfg.provider not in PROVIDERS:
        raise ValueError(f"Unknown provider: {cfg.provider}")
    if cfg.provider == "claude":
        client = anthropic.Anthropic(api_key=cfg.api_key or None, timeout=180, max_retries=2)
        return ClaudeBackend(client, cfg.resolved_model)
    # Ollama ignores the key but the client requires a non-empty value.
    client = OpenAI(
        base_url=PROVIDERS[cfg.provider]["base_url"],
        api_key=cfg.api_key or "not-needed",
        timeout=90,
        max_retries=2,
    )
    return OpenAICompatBackend(client, cfg.resolved_model)
