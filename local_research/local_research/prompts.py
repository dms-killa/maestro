"""Prompt templates tuned for a small (<=3B) instruction model.

Design rules (non-negotiable for this project):
  1. One job per prompt. Never bundle "analyze AND write AND cite" into one call.
  2. Short, imperative instructions. Small models follow short rules better.
  3. Constrain the output shape hard (single word, or small JSON with named keys).
  4. Ground everything in provided text. Forbid outside knowledge explicitly,
     because a small model's parametric memory is the least trustworthy thing it has.
  5. Give a worked example of the exact output format whenever it's cheap to do so.
"""
from __future__ import annotations

from typing import List

from .schemas import Note, Source

# --------------------------------------------------------------------------- #
# Planning: break a topic into focused, answerable sub-questions.
# --------------------------------------------------------------------------- #
PLANNER_SYSTEM = (
    "You are a careful research planner. You split a topic into a few specific, "
    "fact-seeking questions. Each question must be answerable from documents and "
    "must cover a different angle. Do not answer the questions."
)


def planner_user(topic: str, n: int, existing: List[str] | None = None) -> str:
    avoid = ""
    if existing:
        joined = "\n".join(f"- {q}" for q in existing)
        avoid = (
            "\n\nThese questions are already covered; produce DIFFERENT ones that "
            f"fill remaining gaps:\n{joined}"
        )
    return (
        f"Topic: {topic}\n\n"
        f"Write exactly {n} specific research questions about this topic.{avoid}\n\n"
        'Return JSON: {"questions": ["...", "..."]}'
    )


# --------------------------------------------------------------------------- #
# Querying: turn a sub-question into a short keyword search string.
# --------------------------------------------------------------------------- #
QUERY_SYSTEM = (
    "You turn a question into a short keyword search query. Output only keywords, "
    "no punctuation, no sentences, 3 to 8 words."
)


def query_user(question: str) -> str:
    return f"Question: {question}\n\nKeyword query:"


# --------------------------------------------------------------------------- #
# Note extraction: pull atomic, grounded facts from ONE chunk of text.
# --------------------------------------------------------------------------- #
NOTE_SYSTEM = (
    "You extract facts from a source. Rules:\n"
    "- Use ONLY the source text. Never add outside knowledge.\n"
    "- Each fact must be one short, self-contained sentence.\n"
    "- Each fact must include a short verbatim quote copied from the source.\n"
    "- Only extract facts that help answer the question.\n"
    "- If the source has nothing relevant, return an empty list."
)


def note_user(question: str, source: Source, max_notes: int) -> str:
    return (
        f"Question: {question}\n\n"
        f"Source [{source.source_id}]:\n\"\"\"\n{source.text}\n\"\"\"\n\n"
        f"Extract up to {max_notes} relevant facts.\n"
        'Return JSON: {"notes": [{"content": "<one sentence>", '
        '"quote": "<verbatim text copied from the source>"}]}'
    )


# --------------------------------------------------------------------------- #
# Verification: does the source actually support the note? (the trust gate)
# --------------------------------------------------------------------------- #
VERIFY_SYSTEM = (
    "You are a strict fact checker. You decide if a SOURCE supports a CLAIM. "
    "Judge ONLY from the source text. Answer with one word:\n"
    "- supported: the source clearly states the claim.\n"
    "- partial: the source hints at it but is incomplete or indirect.\n"
    "- unsupported: the source does not state it, or contradicts it."
)


def verify_user(claim: str, source_text: str) -> str:
    return (
        f"SOURCE:\n\"\"\"\n{source_text}\n\"\"\"\n\n"
        f"CLAIM: {claim}\n\n"
        "One word (supported / partial / unsupported):"
    )


# --------------------------------------------------------------------------- #
# Reflection: what is still missing? -> drives the next round.
# --------------------------------------------------------------------------- #
REFLECT_SYSTEM = (
    "You review research notes and find gaps. List what important aspects of the "
    "topic are still unanswered by the notes. Be concrete and brief."
)


def reflect_user(topic: str, note_lines: List[str], n: int) -> str:
    notes_block = "\n".join(f"- {ln}" for ln in note_lines) or "(no notes yet)"
    return (
        f"Topic: {topic}\n\nNotes gathered so far:\n{notes_block}\n\n"
        f"List up to {n} specific gaps or open questions not yet answered.\n"
        'Return JSON: {"gaps": ["...", "..."]}'
    )


# --------------------------------------------------------------------------- #
# Synthesis: write ONE section from a small set of verified notes, with cites.
# --------------------------------------------------------------------------- #
SECTION_SYSTEM = (
    "You write one short, factual paragraph using ONLY the given notes. Rules:\n"
    "- Use only information in the notes. Never add outside facts.\n"
    "- After each sentence, cite the note id(s) you used like [note_xxxx].\n"
    "- Be concise and neutral. 2 to 5 sentences."
)


def section_user(question: str, notes: List[Note]) -> str:
    note_block = "\n".join(f"[{n.note_id}] {n.content}" for n in notes) or "(no notes)"
    return (
        f"Question: {question}\n\nVerified notes:\n{note_block}\n\n"
        "Write the paragraph now, citing note ids:"
    )


# --------------------------------------------------------------------------- #
# Executive summary: compress the section answers into a few sentences.
# --------------------------------------------------------------------------- #
SUMMARY_SYSTEM = (
    "You write a brief executive summary using ONLY the provided text. "
    "3 to 5 sentences. Neutral and factual. Do not add new facts or citations."
)


def summary_user(topic: str, body: str) -> str:
    return f"Topic: {topic}\n\nFindings:\n{body}\n\nExecutive summary:"
