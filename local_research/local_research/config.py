"""Configuration for the local research service.

Everything is driven by environment variables so the same code can run as a
FastAPI service or an MCP server on a LAN box. Defaults target a small model
served by Ollama on localhost. The whole design assumes a single, small
(<=3B), CPU-bound model: we trade wall-clock time for thoroughness and
verification, never the other way around.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List


def _get_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass
class Settings:
    """Runtime settings. Read once at process start via :func:`get_settings`."""

    # --- Model endpoint (OpenAI-compatible, e.g. Ollama / llama.cpp / vLLM) ---
    # Ollama exposes an OpenAI-compatible API at /v1. llama.cpp server too.
    base_url: str = field(default_factory=lambda: os.getenv("LR_BASE_URL", "http://127.0.0.1:11434/v1"))
    api_key: str = field(default_factory=lambda: os.getenv("LR_API_KEY", "not-needed"))
    # A small model is mandatory for this design. Examples that run on CPU:
    #   qwen2.5:3b-instruct, llama3.2:3b-instruct, gemma2:2b, phi3.5:3.8b
    model: str = field(default_factory=lambda: os.getenv("LR_MODEL", "qwen2.5:3b-instruct"))

    # Small models drift with long generations; keep outputs bounded and cool.
    temperature: float = field(default_factory=lambda: _get_float("LR_TEMPERATURE", 0.2))
    # Per-call generation cap. Small models are slow, so we keep calls short and
    # composable rather than asking for one giant answer.
    max_tokens: int = field(default_factory=lambda: _get_int("LR_MAX_TOKENS", 768))
    # CPU inference can be very slow; be patient rather than failing fast.
    request_timeout: float = field(default_factory=lambda: _get_float("LR_REQUEST_TIMEOUT", 600.0))
    # Only one in-flight request: a CPU model cannot meaningfully parallelize,
    # and serializing keeps memory predictable.
    max_concurrency: int = field(default_factory=lambda: _get_int("LR_MAX_CONCURRENCY", 1))
    max_retries: int = field(default_factory=lambda: _get_int("LR_MAX_RETRIES", 3))

    # --- Research budget (the knobs that make it "slow but thorough") ---
    # How many sub-questions to break the topic into per round.
    sub_questions: int = field(default_factory=lambda: _get_int("LR_SUB_QUESTIONS", 4))
    # How many reflect-and-dig-deeper rounds to run.
    max_rounds: int = field(default_factory=lambda: _get_int("LR_MAX_ROUNDS", 2))
    # Sources to pull per sub-question.
    results_per_question: int = field(default_factory=lambda: _get_int("LR_RESULTS_PER_QUESTION", 4))
    # Word size of the windows fed to the model. Keep small to respect a small
    # model's effective context and attention.
    chunk_words: int = field(default_factory=lambda: _get_int("LR_CHUNK_WORDS", 450))
    chunk_overlap_words: int = field(default_factory=lambda: _get_int("LR_CHUNK_OVERLAP_WORDS", 60))
    # Max notes the model may extract from a single chunk (kept low on purpose).
    notes_per_chunk: int = field(default_factory=lambda: _get_int("LR_NOTES_PER_CHUNK", 3))

    # --- Retrieval sources ---
    # Local corpus search is always available and LAN/offline-friendly.
    corpus_dir: str = field(default_factory=lambda: os.getenv("LR_CORPUS_DIR", "").strip())
    # Optional best-effort web search (DuckDuckGo HTML). Off by default so the
    # service is fully self-contained unless the operator opts in.
    enable_web: bool = field(default_factory=lambda: _get_bool("LR_ENABLE_WEB", False))
    web_fetch_timeout: float = field(default_factory=lambda: _get_float("LR_WEB_TIMEOUT", 20.0))

    # --- HTTP service ---
    host: str = field(default_factory=lambda: os.getenv("LR_HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: _get_int("LR_PORT", 8077))

    def describe(self) -> dict:
        """A safe-to-log summary (no secrets)."""
        return {
            "base_url": self.base_url,
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "request_timeout": self.request_timeout,
            "sub_questions": self.sub_questions,
            "max_rounds": self.max_rounds,
            "results_per_question": self.results_per_question,
            "chunk_words": self.chunk_words,
            "corpus_dir": self.corpus_dir or "(none)",
            "enable_web": self.enable_web,
        }


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings() -> None:
    """Test helper: force re-read of the environment on next access."""
    global _settings
    _settings = None
