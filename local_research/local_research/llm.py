"""Thin async client for a local, OpenAI-compatible small model.

The whole point of this module is to make a small CPU model *reliable*:
  * one job per call, low temperature, bounded output;
  * tolerant JSON parsing with a single repair retry;
  * constrained-label helper so verification returns exactly one word;
  * a global semaphore so a CPU box is never asked to run two generations at once.

It speaks the standard ``/chat/completions`` API, so it works unchanged against
Ollama, llama.cpp's server, LM Studio, vLLM, or any OpenAI-compatible gateway.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Dict, List, Optional

from openai import AsyncOpenAI

from .config import Settings, get_settings

logger = logging.getLogger("local_research.llm")


class LLMError(RuntimeError):
    pass


_JSON_OBJ_RE = re.compile(r"\{.*\}", re.DOTALL)
_JSON_ARR_RE = re.compile(r"\[.*\]", re.DOTALL)


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        # remove the opening fence (optionally ```json) and the closing fence
        text = re.sub(r"^```[a-zA-Z0-9]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text.strip())
    return text.strip()


def extract_json(text: str) -> Any:
    """Best-effort JSON extraction from a small model's chatty output."""
    cleaned = _strip_code_fences(text)
    for candidate in (cleaned,):
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass
    # Fall back to grabbing the first object/array-looking span.
    for pattern in (_JSON_OBJ_RE, _JSON_ARR_RE):
        m = pattern.search(cleaned)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                continue
    raise ValueError("no parseable JSON found")


class LocalLLM:
    """A patient, single-purpose client around one small local model."""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self._client = AsyncOpenAI(
            base_url=self.settings.base_url,
            api_key=self.settings.api_key or "not-needed",
            timeout=self.settings.request_timeout,
            max_retries=0,  # we own the retry loop
        )
        self._sem = asyncio.Semaphore(max(1, self.settings.max_concurrency))

    async def aclose(self) -> None:
        try:
            await self._client.close()
        except Exception:  # pragma: no cover - best effort
            pass

    async def chat(
        self,
        messages: List[Dict[str, str]],
        *,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        stop: Optional[List[str]] = None,
    ) -> str:
        """Single chat completion with retry/backoff. Returns the text content."""
        temp = self.settings.temperature if temperature is None else temperature
        toks = self.settings.max_tokens if max_tokens is None else max_tokens
        last_err: Optional[Exception] = None
        for attempt in range(self.settings.max_retries):
            try:
                async with self._sem:
                    resp = await self._client.chat.completions.create(
                        model=self.settings.model,
                        messages=messages,
                        temperature=temp,
                        max_tokens=toks,
                        stop=stop,
                    )
                content = resp.choices[0].message.content if resp.choices else None
                if content and content.strip():
                    return content.strip()
                last_err = LLMError("empty response from model")
            except Exception as e:  # network, 5xx, timeouts, etc.
                last_err = e
                logger.warning("LLM call failed (attempt %d/%d): %s", attempt + 1, self.settings.max_retries, e)
            await asyncio.sleep(min(2 ** attempt, 8))
        raise LLMError(f"LLM call failed after {self.settings.max_retries} attempts: {last_err}")

    async def ask_text(self, system: str, user: str, **kw) -> str:
        return await self.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}], **kw
        )

    async def ask_json(
        self,
        system: str,
        user: str,
        *,
        expect: str = "object",
        **kw,
    ) -> Any:
        """Ask for JSON, with one repair pass if the first reply is malformed.

        Small models often wrap JSON in prose or code fences; we parse leniently
        and, on failure, hand the bad output back and ask only for clean JSON.
        """
        guard = (
            "\n\nReply with ONLY valid JSON. No prose, no markdown, no code fences."
        )
        raw = await self.ask_text(system, user + guard, **kw)
        try:
            return extract_json(raw)
        except ValueError:
            repair_user = (
                "The following text was supposed to be valid JSON but could not be "
                "parsed. Return ONLY the corrected JSON "
                f"({expect}), nothing else:\n\n{raw}"
            )
            repaired = await self.ask_text(
                "You convert text into strictly valid JSON.", repair_user, temperature=0.0, **kw
            )
            return extract_json(repaired)  # may raise ValueError -> caller decides

    async def ask_label(
        self,
        system: str,
        user: str,
        labels: List[str],
        *,
        default: Optional[str] = None,
    ) -> str:
        """Force the model to choose exactly one label. Tiny, deterministic call."""
        normalized = {l.lower(): l for l in labels}
        out = await self.ask_text(system, user, temperature=0.0, max_tokens=8)
        token = re.sub(r"[^a-zA-Z_]", " ", out).strip().lower()
        # exact word match first, then substring containment
        for word in token.split():
            if word in normalized:
                return normalized[word]
        for key, val in normalized.items():
            if key in token:
                return val
        if default is not None:
            return default
        return labels[0]
