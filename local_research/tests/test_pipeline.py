"""Offline tests for the research pipeline.

These run without any model or network: a FakeLLM scripts deterministic
responses, and a tiny temp corpus provides retrieval. They verify the control
flow and, crucially, the two verification gates (notes and claims).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from local_research.chunking import chunk_words
from local_research.config import Settings
from local_research.llm import extract_json
from local_research.pipeline import ResearchPipeline
from local_research.schemas import Source
from local_research.search import CorpusSearcher, Retriever


class FakeLLM:
    """Deterministic stand-in for a local model, routed by system-prompt intent."""

    def __init__(self):
        self.calls = []

    async def ask_json(self, system, user, **kw):
        self.calls.append(("json", system[:20]))
        if "research planner" in system:
            return {"questions": ["What is X?", "How does X work?"]}
        if "find gaps" in system:
            return {"gaps": ["What are X's limits?"]}
        if "extract facts" in system:
            # Pull the visible source text and quote a snippet from it.
            return {"notes": [{"content": "X is a system.", "quote": "X is a system"}]}
        return {}

    async def ask_text(self, system, user, **kw):
        self.calls.append(("text", system[:20]))
        if "keyword search query" in system:
            return "x system keywords"
        if "one short, factual paragraph" in system:
            # Cite the first note id present in the prompt.
            import re
            m = re.search(r"\[(note_[0-9a-f]+)\]", user)
            cite = f" [{m.group(1)}]" if m else ""
            return f"X is a system.{cite}"
        if "executive summary" in system:
            return "X is a system that works."
        return "ok"

    async def ask_label(self, system, user, labels, default=None):
        self.calls.append(("label", system[:20]))
        # Verifier: claims about "X is a system" are supported.
        return "supported"


def _settings(corpus_dir: str) -> Settings:
    return Settings(
        corpus_dir=corpus_dir,
        enable_web=False,
        sub_questions=2,
        max_rounds=1,
        results_per_question=2,
        chunk_words=50,
        chunk_overlap_words=5,
        notes_per_chunk=2,
    )


@pytest.fixture
def corpus(tmp_path: Path) -> str:
    d = tmp_path / "corpus"
    d.mkdir()
    (d / "doc1.txt").write_text("X is a system. X is a system that processes data slowly but carefully.")
    (d / "doc2.md").write_text("The system X works by verifying every step against sources.")
    return str(d)


def test_chunking_overlap():
    text = " ".join(str(i) for i in range(120))
    chunks = chunk_words(text, size=50, overlap=10)
    assert len(chunks) >= 2
    assert all(len(c.split()) <= 50 for c in chunks)


def test_extract_json_from_fenced_and_prose():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Sure! Here you go: {"a": [1,2]} done') == {"a": [1, 2]}


def test_corpus_search_returns_sources(corpus):
    s = _settings(corpus)
    searcher = CorpusSearcher(corpus, s)
    results = searcher.search("system X data", k=3)
    assert results
    assert all(isinstance(r, Source) for r in results)


def test_pipeline_runs_end_to_end_with_verification(corpus):
    settings = _settings(corpus)
    llm = FakeLLM()
    retriever = Retriever(settings)
    pipeline = ResearchPipeline(llm, retriever, settings)

    report = asyncio.run(pipeline.run("Tell me about X"))

    # Plan produced sub-questions, each researched.
    assert report.sub_questions
    # Verified notes exist and all are usable (supported/partial).
    assert report.notes
    assert all(n.is_usable for n in report.notes)
    # Every claim in the report was verified.
    assert report.claims
    assert all(c.verdict in ("supported", "partial", "unsupported") for c in report.claims)
    # Markdown report and stats are populated.
    assert "Research Report" in report.markdown
    assert report.stats["notes"] == len(report.notes)
    assert report.stats["model"] == settings.model


def test_pipeline_requires_a_source():
    settings = Settings(corpus_dir="", enable_web=False)
    pipeline = ResearchPipeline(FakeLLM(), Retriever(settings), settings)
    with pytest.raises(RuntimeError):
        asyncio.run(pipeline.run("anything"))


def test_progress_events_emitted(corpus):
    settings = _settings(corpus)
    events = []
    pipeline = ResearchPipeline(
        FakeLLM(), Retriever(settings), settings, progress=lambda e: events.append(e)
    )
    asyncio.run(pipeline.run("Tell me about X"))
    stages = {e["stage"] for e in events}
    assert {"start", "plan", "write", "verify", "done"} <= stages
