"""FastAPI front-end for the local research service.

Designed to be exposed on a LAN (``LR_HOST=0.0.0.0``). Research runs are slow, so
the API is job-oriented: submit a topic, then poll or stream progress. A blocking
``/research/sync`` endpoint is also provided for simple scripts and for the MCP
server to reuse.

Run:  python -m local_research.app
  or: uvicorn local_research.app:app --host 0.0.0.0 --port 8077
"""
from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .config import get_settings
from .llm import LocalLLM
from .pipeline import ResearchPipeline
from .schemas import ResearchReport
from .search import Retriever
from .store import Job, JobStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("local_research.app")


class ResearchRequest(BaseModel):
    topic: str = Field(..., min_length=3, description="The topic or question to research.")
    # Optional per-run budget overrides (otherwise env defaults apply).
    sub_questions: Optional[int] = Field(None, ge=1, le=12)
    max_rounds: Optional[int] = Field(None, ge=1, le=6)
    results_per_question: Optional[int] = Field(None, ge=1, le=12)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    app.state.llm = LocalLLM(settings)
    app.state.store = JobStore()
    logger.info("Local research service starting with %s", json.dumps(settings.describe()))
    try:
        yield
    finally:
        await app.state.llm.aclose()


app = FastAPI(title="Local Research", version="0.1.0", lifespan=lifespan)


def _settings_for(req: ResearchRequest):
    s = get_settings()
    overrides = {}
    if req.sub_questions is not None:
        overrides["sub_questions"] = req.sub_questions
    if req.max_rounds is not None:
        overrides["max_rounds"] = req.max_rounds
    if req.results_per_question is not None:
        overrides["results_per_question"] = req.results_per_question
    return replace(s, **overrides) if overrides else s


async def _run_job(job: Job, settings) -> None:
    job.status = "running"

    async def on_progress(event: dict) -> None:
        job.add_event(event)

    try:
        retriever = Retriever(settings)
        pipeline = ResearchPipeline(app.state.llm, retriever, settings, progress=on_progress)
        report = await pipeline.run(job.topic)
        job.finish(report)
    except Exception as e:  # noqa: BLE001
        logger.exception("Research job %s failed", job.job_id)
        job.fail(str(e))


@app.get("/health")
async def health():
    return {"status": "ok", "model": get_settings().model}


@app.get("/config")
async def config():
    return get_settings().describe()


@app.post("/research")
async def start_research(req: ResearchRequest):
    """Start a research job in the background. Returns a job id to poll/stream."""
    settings = _settings_for(req)
    job = app.state.store.create(req.topic)
    asyncio.create_task(_run_job(job, settings))
    return {"job_id": job.job_id, "status": job.status, "poll": f"/research/{job.job_id}",
            "stream": f"/research/{job.job_id}/stream"}


@app.post("/research/sync", response_model=ResearchReport)
async def research_sync(req: ResearchRequest):
    """Run research to completion and return the full report. Blocks (can be slow)."""
    settings = _settings_for(req)
    retriever = Retriever(settings)
    pipeline = ResearchPipeline(app.state.llm, retriever, settings)
    try:
        return await pipeline.run(req.topic)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/research/{job_id}")
async def get_job(job_id: str):
    job = app.state.store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return {
        "job_id": job.job_id,
        "topic": job.topic,
        "status": job.status,
        "error": job.error,
        "events": job.events,
        "report": job.report.model_dump(mode="json") if job.report else None,
    }


@app.get("/research/{job_id}/stream")
async def stream_job(job_id: str):
    job = app.state.store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")

    async def event_gen():
        sent = 0
        while True:
            while sent < len(job.events):
                yield f"data: {json.dumps(job.events[sent])}\n\n"
                sent += 1
            if job.status in ("done", "error"):
                final = {"stage": job.status, "report_available": job.report is not None}
                yield f"data: {json.dumps(final)}\n\n"
                return
            job._updated.clear()
            try:
                await asyncio.wait_for(job._updated.wait(), timeout=15.0)
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


def main() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run("local_research.app:app", host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
