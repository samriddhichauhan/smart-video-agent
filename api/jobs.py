"""Background job execution, kept separate from request handlers.

Request handlers only validate input and enqueue work. Heavy processing
(download, FFmpeg, Whisper, Mistral) runs in thread pools:

* ``media`` pool: downloads + Whisper. Defaults to 1 worker, because Whisper is
  CPU/RAM-heavy and the model is shared.
* ``llm`` pool: Mistral calls, which mostly wait on the network.

Jobs are stored in memory. That fits a single-process deployment; switching to
Redis/Celery later only needs a new ``JobManager`` with the same interface.
"""

from __future__ import annotations

import copy
import threading
import uuid
from collections import OrderedDict
from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable

from api.errors import QueueFullError, describe_error
from core.exceptions import VideoAssistantError
from core.logging_config import get_logger

logger = get_logger(__name__)


class JobType(str, Enum):
    video = "video"
    transcription = "transcription"
    translation = "translation"
    summary = "summary"
    quiz = "quiz"


class JobStatus(str, Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Job:
    id: str
    type: JobType
    status: JobStatus = JobStatus.queued
    stage: str = "queued"
    input: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] = field(default_factory=dict)
    error: dict[str, str] | None = None
    created_at: datetime = field(default_factory=_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None

    @property
    def is_active(self) -> bool:
        return self.status in (JobStatus.queued, JobStatus.running)


class JobContext:
    """Handed to work functions so they can report progress and partial results."""

    def __init__(self, manager: "JobManager", job_id: str):
        self._manager = manager
        self.job_id = job_id

    def set_stage(self, stage: str) -> None:
        self._manager._update(self.job_id, stage=stage)

    def set_result(self, **values: Any) -> None:
        self._manager._update_result(self.job_id, values)


WorkFn = Callable[[JobContext], None]


class JobManager:
    def __init__(
        self,
        media_executor: Executor,
        llm_executor: Executor,
        max_pending_jobs: int = 20,
        max_stored_jobs: int = 200,
    ):
        self._executors = {"media": media_executor, "llm": llm_executor}
        self._max_pending = max_pending_jobs
        self._max_stored = max_stored_jobs
        self._jobs: "OrderedDict[str, Job]" = OrderedDict()
        self._lock = threading.Lock()

    @classmethod
    def from_settings(cls, settings) -> "JobManager":
        return cls(
            media_executor=ThreadPoolExecutor(settings.media_workers, thread_name_prefix="media"),
            llm_executor=ThreadPoolExecutor(settings.llm_workers, thread_name_prefix="llm"),
            max_pending_jobs=settings.max_pending_jobs,
            max_stored_jobs=settings.max_stored_jobs,
        )

    # ---------- public API ----------

    def submit(self, job_type: JobType, work: WorkFn, *, pool: str, job_input: dict | None = None) -> Job:
        with self._lock:
            active = sum(1 for j in self._jobs.values() if j.is_active)
            if active >= self._max_pending:
                raise QueueFullError(
                    f"Too many jobs in progress ({active}). Try again later."
                )
            job = Job(id=uuid.uuid4().hex, type=job_type, input=job_input or {})
            self._jobs[job.id] = job
            self._evict_locked()
            snapshot = copy.deepcopy(job)

        logger.info("Job %s (%s) queued on %s pool", job.id, job_type.value, pool)
        self._executors[pool].submit(self._run, job.id, work)
        return snapshot

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return copy.deepcopy(job) if job else None

    def list(self, limit: int = 50) -> list[Job]:
        with self._lock:
            jobs = list(self._jobs.values())[-limit:]
            return [copy.deepcopy(j) for j in reversed(jobs)]

    def stats(self) -> dict[str, int]:
        with self._lock:
            counts = {s.value: 0 for s in JobStatus}
            for j in self._jobs.values():
                counts[j.status.value] += 1
            return counts

    def shutdown(self) -> None:
        for executor in self._executors.values():
            executor.shutdown(wait=False, cancel_futures=True)

    # ---------- internals ----------

    def _run(self, job_id: str, work: WorkFn) -> None:
        self._update(job_id, status=JobStatus.running, stage="running", started_at=_now())
        try:
            work(JobContext(self, job_id))
        except VideoAssistantError as exc:
            logger.warning("Job %s failed: %s", job_id, exc.user_message)
            self._finish(job_id, JobStatus.failed, {"code": describe_error(exc)[0], "message": exc.user_message})
        except Exception:
            logger.exception("Job %s crashed", job_id)
            self._finish(job_id, JobStatus.failed, {
                "code": "internal_error",
                "message": "An unexpected error occurred while processing the job.",
            })
        else:
            logger.info("Job %s succeeded", job_id)
            self._finish(job_id, JobStatus.succeeded, None)

    def _finish(self, job_id: str, status: JobStatus, error: dict | None) -> None:
        self._update(job_id, status=status, stage=status.value, error=error, finished_at=_now())

    def _update(self, job_id: str, **fields: Any) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job:
                for key, value in fields.items():
                    setattr(job, key, value)

    def _update_result(self, job_id: str, values: dict) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job:
                job.result.update(values)

    def _evict_locked(self) -> None:
        """Drop the oldest finished jobs once the store is over capacity."""
        if len(self._jobs) <= self._max_stored:
            return
        for job_id in [jid for jid, j in self._jobs.items() if not j.is_active]:
            if len(self._jobs) <= self._max_stored:
                break
            del self._jobs[job_id]
