"""Background job execution, kept separate from request handlers.

Request handlers validate input and enqueue work. Heavy processing (download,
FFmpeg, Whisper, Mistral) runs in thread pools:

* ``media`` pool: downloads + Whisper (default 1 worker: Whisper is CPU/RAM
  heavy and the model is shared).
* ``llm`` pool: Mistral calls, which mostly wait on the network.

Job state lives in the ``processing_jobs`` table, so it survives restarts and
is scoped to the user who submitted it. Jobs that were queued or running when
the process stopped are marked failed at startup (``recover_interrupted``).
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from concurrent.futures import Executor, ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from api.errors import QueueFullError, describe_error
from api.repository import count_active_jobs
from core.exceptions import VideoAssistantError
from core.logging_config import get_logger
from db.models import JobStatus, JobType, ProcessingJob
from db.session import session_scope

logger = get_logger(__name__)

__all__ = ["JobManager", "JobContext", "JobStatus", "JobType", "WorkFn"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


class JobContext:
    """Handed to work functions: progress reporting, DB access and result linking."""

    def __init__(self, manager: "JobManager", job_id: uuid.UUID, user_id: uuid.UUID):
        self._manager = manager
        self.job_id = job_id
        self.user_id = user_id

    def set_stage(self, stage: str) -> None:
        self._manager._update(self.job_id, stage=stage[:32])

    @contextmanager
    def session(self) -> Iterator[Session]:
        with session_scope(self._manager.session_factory) as db:
            yield db

    def link(self, db: Session, **result_ids: Any) -> None:
        """Attach produced resources (video_id, transcript_id, summary_id, quiz_id) to the job."""
        db.execute(update(ProcessingJob).where(ProcessingJob.id == self.job_id).values(**result_ids))


WorkFn = Callable[[JobContext], None]


class JobManager:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        media_executor: Executor,
        llm_executor: Executor,
        max_pending_jobs: int = 20,
        max_active_jobs_per_user: int = 3,
    ):
        self.session_factory = session_factory
        self._executors = {"media": media_executor, "llm": llm_executor}
        self._max_pending = max_pending_jobs
        self._max_per_user = max_active_jobs_per_user
        self._submit_lock = threading.Lock()

    @classmethod
    def from_settings(cls, settings, session_factory: sessionmaker[Session]) -> "JobManager":
        return cls(
            session_factory,
            media_executor=ThreadPoolExecutor(settings.media_workers, thread_name_prefix="media"),
            llm_executor=ThreadPoolExecutor(settings.llm_workers, thread_name_prefix="llm"),
            max_pending_jobs=settings.max_pending_jobs,
            max_active_jobs_per_user=settings.max_active_jobs_per_user,
        )

    # ---------- public API ----------

    def submit(
        self,
        user_id: uuid.UUID,
        job_type: JobType,
        work: WorkFn,
        *,
        pool: str,
        job_input: dict | None = None,
        join: bool = False,
    ) -> ProcessingJob:
        """Queue work. With ``join``, a job already doing exactly this is returned instead of a second one."""
        # The lock makes "count active jobs, then insert" atomic within this process.
        with self._submit_lock, session_scope(self.session_factory) as db:
            if join:
                active = db.scalars(select(ProcessingJob).where(
                    ProcessingJob.user_id == user_id, ProcessingJob.type == job_type,
                    ProcessingJob.status.in_([JobStatus.queued, JobStatus.running]),
                )).all()
                same = next((j for j in active if j.input == (job_input or {})), None)
                if same:
                    db.expunge(same)
                    return same
            if count_active_jobs(db) >= self._max_pending:
                raise QueueFullError("The server is busy. Try again later.")
            active_for_user = count_active_jobs(db, user_id)
            if active_for_user >= self._max_per_user:
                raise QueueFullError(
                    f"You already have {active_for_user} jobs in progress "
                    f"(limit {self._max_per_user}). Wait for one to finish."
                )
            job = ProcessingJob(user_id=user_id, type=job_type, input=job_input or {})
            db.add(job)
            db.flush()
            db.refresh(job)
            db.expunge(job)

        logger.info("Job %s (%s) queued on %s pool", job.id, job_type.value, pool)
        self._executors[pool].submit(self._run, job.id, user_id, work)
        return job

    def record_cached(self, user_id: uuid.UUID, job_type: JobType, job_input: dict, **result_ids: Any) -> ProcessingJob:
        """A finished job pointing at an existing result, so clients handle cached results like any other."""
        now = _now()
        with session_scope(self.session_factory) as db:
            job = ProcessingJob(user_id=user_id, type=job_type, input={**job_input, "cached": True},
                                status=JobStatus.succeeded, stage=JobStatus.succeeded.value,
                                started_at=now, finished_at=now, **result_ids)
            db.add(job)
            db.flush()
            db.refresh(job)
            db.expunge(job)
        return job

    def stats(self) -> dict[str, int]:
        with session_scope(self.session_factory) as db:
            rows = db.execute(select(ProcessingJob.status, func.count()).group_by(ProcessingJob.status)).all()
        counts = {s.value: 0 for s in JobStatus}
        for status, n in rows:
            counts[JobStatus(status).value] = n
        return counts

    def recover_interrupted(self) -> int:
        """Mark jobs left queued/running by a previous process as failed."""
        with session_scope(self.session_factory) as db:
            result = db.execute(
                update(ProcessingJob)
                .where(ProcessingJob.status.in_([JobStatus.queued, JobStatus.running]))
                .values(
                    status=JobStatus.failed,
                    stage=JobStatus.failed.value,
                    error_code="interrupted",
                    error_message="The server restarted before this job finished. Please resubmit.",
                    finished_at=_now(),
                )
            )
        if result.rowcount:
            logger.warning("Marked %d interrupted job(s) as failed", result.rowcount)
        return result.rowcount

    def shutdown(self, wait: bool = False) -> None:
        """Stop accepting work. Queued jobs are cancelled; with ``wait`` running ones finish first."""
        for executor in self._executors.values():
            executor.shutdown(wait=wait, cancel_futures=True)

    # ---------- internals ----------

    def _run(self, job_id: uuid.UUID, user_id: uuid.UUID, work: WorkFn) -> None:
        self._update(job_id, status=JobStatus.running, stage="running", started_at=_now())
        try:
            work(JobContext(self, job_id, user_id))
        except VideoAssistantError as exc:
            logger.warning("Job %s failed: %s", job_id, exc.user_message)
            self._finish(job_id, JobStatus.failed, describe_error(exc)[0], exc.user_message)
        except Exception:
            logger.exception("Job %s crashed", job_id)
            self._finish(job_id, JobStatus.failed, "internal_error",
                         "An unexpected error occurred while processing the job.")
        else:
            logger.info("Job %s succeeded", job_id)
            self._finish(job_id, JobStatus.succeeded, None, None)

    def _finish(self, job_id, status: JobStatus, code: str | None, message: str | None) -> None:
        self._update(
            job_id, status=status, stage=status.value,
            error_code=code, error_message=message[:1000] if message else None,
            finished_at=_now(),
        )

    def _update(self, job_id: uuid.UUID, **values: Any) -> None:
        try:
            with session_scope(self.session_factory) as db:
                db.execute(update(ProcessingJob).where(ProcessingJob.id == job_id).values(**values))
        except Exception:
            logger.exception("Could not update job %s", job_id)
