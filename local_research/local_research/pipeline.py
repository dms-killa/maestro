"""The slow, thorough, verified research loop.

This is the heart of the project. It distils MAESTRO's multi-agent flow into a
single-small-model pipeline that prioritises correctness over speed:

    plan -> (per sub-question) retrieve -> extract grounded notes -> VERIFY each
    note against its source -> reflect on gaps -> dig again -> synthesise cited
    sections -> VERIFY every claim in the final report.

Two verification gates (note-level and claim-level) are what let a small,
fallible model produce trustworthy output: anything it can't ground in retrieved
text is dropped or flagged, never asserted.
"""
from __future__ import annotations

import inspect
import logging
import re
import time
from typing import Awaitable, Callable, List, Optional, Union

from .config import Settings, get_settings
from .llm import LocalLLM
from . import prompts
from .schemas import Claim, Note, ResearchReport, Source, SubQuestion
from .search import Retriever

logger = logging.getLogger("local_research.pipeline")

ProgressCallback = Callable[[dict], Union[None, Awaitable[None]]]
_CITE_RE = re.compile(r"\[(note_[0-9a-fA-F]+)\]")


class ResearchPipeline:
    def __init__(
        self,
        llm: LocalLLM,
        retriever: Retriever,
        settings: Optional[Settings] = None,
        progress: Optional[ProgressCallback] = None,
    ):
        self.llm = llm
        self.retriever = retriever
        self.settings = settings or get_settings()
        self._progress = progress
        self._sources: dict[str, Source] = {}

    # --- progress helper ------------------------------------------------- #
    async def _emit(self, stage: str, message: str, **extra) -> None:
        logger.info("[%s] %s", stage, message)
        if self._progress is None:
            return
        event = {"stage": stage, "message": message, "ts": time.time(), **extra}
        result = self._progress(event)
        if inspect.isawaitable(result):
            await result

    # --- pipeline steps -------------------------------------------------- #
    async def _plan(self, topic: str, existing: List[str]) -> List[str]:
        data = await self.llm.ask_json(
            prompts.PLANNER_SYSTEM,
            prompts.planner_user(topic, self.settings.sub_questions, existing or None),
        )
        questions = data.get("questions", []) if isinstance(data, dict) else []
        cleaned = [q.strip() for q in questions if isinstance(q, str) and q.strip()]
        return cleaned[: self.settings.sub_questions]

    async def _make_query(self, question: str) -> str:
        try:
            q = await self.llm.ask_text(
                prompts.QUERY_SYSTEM, prompts.query_user(question), temperature=0.0, max_tokens=32
            )
            q = q.strip().strip('"').splitlines()[0]
            return q or question
        except Exception:
            return question

    async def _extract_notes(self, question: str, source: Source) -> List[Note]:
        try:
            data = await self.llm.ask_json(
                prompts.NOTE_SYSTEM,
                prompts.note_user(question, source, self.settings.notes_per_chunk),
            )
        except Exception as e:
            logger.warning("Note extraction failed for %s: %s", source.source_id, e)
            return []
        items = data.get("notes", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
        notes: List[Note] = []
        for item in items[: self.settings.notes_per_chunk]:
            if not isinstance(item, dict):
                continue
            content = (item.get("content") or "").strip()
            if not content:
                continue
            notes.append(
                Note(
                    content=content,
                    source_id=source.source_id,
                    quote=(item.get("quote") or "").strip(),
                    question=question,
                )
            )
        return notes

    async def _verify_note(self, note: Note) -> Note:
        source = self._sources.get(note.source_id)
        source_text = source.text if source else (note.quote or "")
        verdict = await self.llm.ask_label(
            prompts.VERIFY_SYSTEM,
            prompts.verify_user(note.content, source_text),
            labels=["supported", "partial", "unsupported"],
            default="partial",
        )
        note.verdict = verdict  # type: ignore[assignment]
        return note

    async def _research_question(self, sq: SubQuestion) -> SubQuestion:
        query = await self._make_query(sq.question)
        await self._emit("retrieve", f"Searching: {query}", question=sq.question)
        sources = self.retriever.search(query, self.settings.results_per_question)
        if not sources:
            await self._emit("retrieve", "No sources found", question=sq.question)
            return sq
        for source in sources:
            self._sources[source.source_id] = source
            raw_notes = await self._extract_notes(sq.question, source)
            for note in raw_notes:
                verified = await self._verify_note(note)
                if verified.is_usable:
                    sq.notes.append(verified)
                    await self._emit(
                        "note",
                        f"[{verified.verdict}] {verified.content}",
                        note_id=verified.note_id,
                        source_id=verified.source_id,
                    )
                else:
                    await self._emit("note_dropped", f"Dropped unsupported: {note.content}")
        return sq

    async def _reflect(self, topic: str, notes: List[Note]) -> List[str]:
        note_lines = [n.content for n in notes][:40]
        try:
            data = await self.llm.ask_json(
                prompts.REFLECT_SYSTEM,
                prompts.reflect_user(topic, note_lines, self.settings.sub_questions),
            )
        except Exception:
            return []
        gaps = data.get("gaps", []) if isinstance(data, dict) else []
        return [g.strip() for g in gaps if isinstance(g, str) and g.strip()][: self.settings.sub_questions]

    async def _write_section(self, sq: SubQuestion) -> str:
        if not sq.notes:
            return f"### {sq.question}\n\n_No verified findings for this question._\n"
        text = await self.llm.ask_text(
            prompts.SECTION_SYSTEM,
            prompts.section_user(sq.question, sq.notes),
            temperature=max(0.2, self.settings.temperature),
        )
        return f"### {sq.question}\n\n{text.strip()}\n"

    async def _verify_claims(self, body: str, notes_by_id: dict[str, Note]) -> List[Claim]:
        claims: List[Claim] = []
        # A "claim" is any sentence that carries one or more [note_xxx] citations.
        for sentence in re.split(r"(?<=[.!?])\s+", body):
            cite_ids = _CITE_RE.findall(sentence)
            if not cite_ids:
                continue
            text = _CITE_RE.sub("", sentence).strip()
            context = "\n".join(
                notes_by_id[cid].content for cid in cite_ids if cid in notes_by_id
            )
            if not context:
                claims.append(Claim(text=text, cited_note_ids=cite_ids, verdict="unsupported",
                                    verifier_reason="cited notes not found"))
                continue
            verdict = await self.llm.ask_label(
                prompts.VERIFY_SYSTEM,
                prompts.verify_user(text, context),
                labels=["supported", "partial", "unsupported"],
                default="partial",
            )
            claims.append(Claim(text=text, cited_note_ids=cite_ids, verdict=verdict))  # type: ignore[arg-type]
            await self._emit("claim", f"[{verdict}] {text}")
        return claims

    # --- top-level orchestration ---------------------------------------- #
    async def run(self, topic: str) -> ResearchReport:
        start = time.time()
        await self._emit("start", f"Researching: {topic}", topic=topic)
        if not self.retriever.available:
            raise RuntimeError(
                "No retrieval source configured. Set LR_CORPUS_DIR and/or LR_ENABLE_WEB=1."
            )

        all_subqs: List[SubQuestion] = []
        asked: List[str] = []

        for round_idx in range(self.settings.max_rounds):
            if round_idx == 0:
                await self._emit("plan", "Planning sub-questions")
                questions = await self._plan(topic, existing=[])
            else:
                await self._emit("reflect", "Reflecting on gaps")
                gaps = await self._reflect(topic, [n for sq in all_subqs for n in sq.notes])
                # Re-plan focused questions from the identified gaps.
                questions = gaps or await self._plan(topic, existing=asked)
            questions = [q for q in questions if q not in asked]
            if not questions:
                await self._emit("plan", "No further questions; stopping early")
                break
            await self._emit("plan", f"Round {round_idx + 1}: {len(questions)} questions",
                             questions=questions, round=round_idx + 1)

            for q in questions:
                asked.append(q)
                sq = SubQuestion(question=q, round_index=round_idx)
                await self._emit("question", q, round=round_idx + 1)
                await self._research_question(sq)
                all_subqs.append(sq)

        # --- synthesis (verified notes only) ---
        await self._emit("write", "Writing sections from verified notes")
        sections: List[str] = []
        for sq in all_subqs:
            sections.append(await self._write_section(sq))
        body = "\n".join(sections)

        all_notes = [n for sq in all_subqs for n in sq.notes]
        notes_by_id = {n.note_id: n for n in all_notes}

        # --- final claim verification pass ---
        await self._emit("verify", "Verifying every cited claim")
        claims = await self._verify_claims(body, notes_by_id)

        # --- executive summary ---
        await self._emit("summarize", "Writing executive summary")
        try:
            summary = (await self.llm.ask_text(
                prompts.SUMMARY_SYSTEM, prompts.summary_user(topic, _strip_citations(body))
            )).strip()
        except Exception:
            summary = ""

        report = ResearchReport(
            topic=topic,
            summary=summary,
            sub_questions=all_subqs,
            notes=all_notes,
            claims=claims,
            sources=list(self._sources.values()),
        )
        report.markdown = self._render_markdown(report, body)
        report.stats = self._compute_stats(report, time.time() - start)
        await self._emit("done", "Research complete", stats=report.stats)
        return report

    # --- rendering ------------------------------------------------------- #
    def _render_markdown(self, report: ResearchReport, body: str) -> str:
        lines = [f"# Research Report: {report.topic}", ""]
        if report.summary:
            lines += ["## Executive Summary", "", report.summary, ""]
        lines += ["## Findings", "", body, ""]

        flagged = [c for c in report.claims if c.verdict == "unsupported"]
        if flagged:
            lines += ["## ⚠️ Unverified Claims", ""]
            lines += [f"- {c.text}" for c in flagged]
            lines += [""]

        lines += ["## Sources", ""]
        for s in report.sources:
            lines.append(f"- {s.short_ref()} — {s.location}")
        return "\n".join(lines)

    def _compute_stats(self, report: ResearchReport, elapsed: float) -> dict:
        verdict_counts = {"supported": 0, "partial": 0, "unsupported": 0}
        for n in report.notes:
            verdict_counts[n.verdict] = verdict_counts.get(n.verdict, 0) + 1
        claim_counts = {"supported": 0, "partial": 0, "unsupported": 0}
        for c in report.claims:
            claim_counts[c.verdict] = claim_counts.get(c.verdict, 0) + 1
        return {
            "elapsed_sec": round(elapsed, 1),
            "sub_questions": len(report.sub_questions),
            "sources": len(report.sources),
            "notes": len(report.notes),
            "note_verdicts": verdict_counts,
            "claims": len(report.claims),
            "claim_verdicts": claim_counts,
            "model": self.settings.model,
        }


def _strip_citations(text: str) -> str:
    return _CITE_RE.sub("", text)
