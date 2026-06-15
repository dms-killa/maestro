"""Pydantic schemas for the research pipeline.

Kept deliberately small. Every fact the system emits is a :class:`Note` that is
tied to a concrete source span, and every note must pass a grounding check
before it can be used. This mirrors MAESTRO's note/verification model but is
trimmed to what a small model can reliably produce.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


Verdict = Literal["supported", "partial", "unsupported"]


class Source(BaseModel):
    """A retrieved source span the model is allowed to read."""

    source_id: str = Field(default_factory=lambda: f"src_{uuid.uuid4().hex[:8]}")
    title: str = ""
    origin: Literal["corpus", "web"] = "corpus"
    location: str = ""  # file path or URL
    text: str = ""  # the chunk text actually shown to the model

    def short_ref(self) -> str:
        label = self.title or self.location or self.source_id
        return f"[{self.source_id}] {label}".strip()


class Note(BaseModel):
    """A single atomic fact extracted from one source, with its grounding."""

    note_id: str = Field(default_factory=lambda: f"note_{uuid.uuid4().hex[:8]}")
    content: str = Field(..., description="One self-contained factual statement.")
    source_id: str = Field(..., description="The source this note was drawn from.")
    quote: str = Field("", description="Verbatim span from the source supporting the note.")
    question: str = Field("", description="The sub-question this note answers.")
    verdict: Verdict = "partial"
    verifier_reason: str = ""

    @property
    def is_usable(self) -> bool:
        return self.verdict in ("supported", "partial")


class SubQuestion(BaseModel):
    question: str
    round_index: int = 0
    notes: List[Note] = Field(default_factory=list)


class Claim(BaseModel):
    """A sentence in the final report and the verification of its citations."""

    text: str
    cited_note_ids: List[str] = Field(default_factory=list)
    verdict: Verdict = "partial"
    verifier_reason: str = ""


class ResearchReport(BaseModel):
    topic: str
    summary: str = ""
    markdown: str = ""
    notes: List[Note] = Field(default_factory=list)
    sub_questions: List[SubQuestion] = Field(default_factory=list)
    claims: List[Claim] = Field(default_factory=list)
    sources: List[Source] = Field(default_factory=list)
    stats: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)
