"""LLMClient: thin wrapper around the Anthropic SDK.

All LLM calls in faam go through this module. No prompt logic lives here —
only the mechanics of calling the API and returning text.
"""
from __future__ import annotations

import json
from typing import Any

import anthropic

from .config import WikiConfig


class LLMClient:
    """Synchronous Anthropic Claude client used internally by faam pipelines."""

    def __init__(self, config: WikiConfig) -> None:
        self._config = config
        self._client = anthropic.Anthropic(api_key=config.resolved_api_key())

    # ── Core call ────────────────────────────────────────────────────────────

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> str:
        """Send a prompt and return the raw text response."""
        messages = [{"role": "user", "content": prompt}]
        kwargs: dict[str, Any] = {
            "model": self._config.model,
            "max_tokens": max_tokens or self._config.max_tokens,
            "temperature": temperature,
            "messages": messages,
        }
        if system:
            kwargs["system"] = system

        response = self._client.messages.create(**kwargs)
        return response.content[0].text  # type: ignore[union-attr]

    def complete_json(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> Any:
        """Send a prompt, parse the response as JSON, and return the parsed object.

        Strips markdown code fences if the model wraps the JSON in them.
        Raises ``ValueError`` if parsing fails.
        """
        raw = self.complete(
            prompt,
            system=system,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        text = _strip_json_fences(raw)
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"LLM returned non-JSON response: {raw[:300]!r}"
            ) from exc


# ---------------------------------------------------------------------------
# Async client
# ---------------------------------------------------------------------------

class AsyncLLMClient:
    """Async Anthropic Claude client."""

    def __init__(self, config: WikiConfig) -> None:
        self._config = config
        self._client = anthropic.AsyncAnthropic(api_key=config.resolved_api_key())

    async def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> str:
        messages = [{"role": "user", "content": prompt}]
        kwargs: dict[str, Any] = {
            "model": self._config.model,
            "max_tokens": max_tokens or self._config.max_tokens,
            "temperature": temperature,
            "messages": messages,
        }
        if system:
            kwargs["system"] = system

        response = await self._client.messages.create(**kwargs)
        return response.content[0].text  # type: ignore[union-attr]

    async def complete_json(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> Any:
        raw = await self.complete(
            prompt,
            system=system,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        text = _strip_json_fences(raw)
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"LLM returned non-JSON response: {raw[:300]!r}"
            ) from exc


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _strip_json_fences(text: str) -> str:
    """Remove markdown code fences that models sometimes wrap JSON in."""
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        # Drop opening fence (```json or ```) and closing fence (```)
        inner = lines[1:] if lines[0].startswith("```") else lines
        if inner and inner[-1].strip() == "```":
            inner = inner[:-1]
        text = "\n".join(inner)
    return text.strip()
