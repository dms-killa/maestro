"""In-memory job store with progress events.

Research runs are slow (minutes on CPU), so the HTTP API runs them as background
jobs. Clients submit a topic, poll status, or stream events. State is in-process
and ephemeral by design — this is a single-box LAN tool, not a cluster service.
"""
from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .schemas import ResearchReport


@dataclass
class Job:
    job_id: str
    topic: str
    status: str = "queued"  # queued | running | done | error
    events: List[dict] = field(default_factory=list)
    report: Optional[ResearchReport] = None
    error: Optional[str] = None
    # Async signal so streamers can wake up when a new event arrives.
    _updated: asyncio.Event = field(default_factory=asyncio.Event)

    def add_event(self, event: dict) -> None:
        self.events.append(event)
        self._updated.set()

    def finish(self, report: ResearchReport) -> None:
        self.status = "done"
        self.report = report
        self._updated.set()

    def fail(self, message: str) -> None:
        self.status = "error"
        self.error = message
        self._updated.set()


class JobStore:
    def __init__(self) -> None:
        self._jobs: Dict[str, Job] = {}

    def create(self, topic: str) -> Job:
        job_id = uuid.uuid4().hex[:12]
        job = Job(job_id=job_id, topic=topic)
        self._jobs[job_id] = job
        return job

    def get(self, job_id: str) -> Optional[Job]:
        return self._jobs.get(job_id)

    def list(self) -> List[Job]:
        return list(self._jobs.values())
