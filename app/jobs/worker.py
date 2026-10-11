"""Workers em thread que consomem a fila persistente (app/jobs/queue.py).

Um thread por "lane": `pipeline` (transcrição/scoring — pesado, um de cada
vez para não estourar RAM com Whisper + embeddings) e `render` (cortes).
"""

import logging
import threading
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.jobs import queue
from app.jobs.handlers import HANDLERS
from app.logging_config import log_duration
from app.models.job import Job

logger = logging.getLogger(__name__)

IDLE_POLL_SECONDS = 2.0
LANES = ("pipeline", "render")


def run_one(db: Session, job: Job) -> None:
    handler = HANDLERS[job.type]

    def report_progress(fraction: float) -> None:
        job.progress = max(0.0, min(fraction, 1.0))
        db.commit()

    try:
        with log_duration(logger, f"job_{job.type.value}", job_id=str(job.id), video_id=str(job.video_id)):
            result = handler(db, job, report_progress)
    except Exception as exc:  # noqa: BLE001 — job nunca derruba o worker
        db.rollback()
        queue.mark_failed_or_retry(db, job, str(exc) or exc.__class__.__name__)
        return
    queue.mark_succeeded(db, job, result)


def process_available(lane: str, session_factory: Callable[[], Session] = SessionLocal) -> int:
    """Processa tudo que estiver na fila da lane e retorna quantos jobs rodou
    (também usado nos testes, sem threads)."""
    processed = 0
    while True:
        db = session_factory()
        try:
            job = queue.claim_next(db, lane)
            if job is None:
                return processed
            run_one(db, job)
            processed += 1
        finally:
            db.close()


class JobWorker:
    def __init__(self, session_factory: Callable[[], Session] = SessionLocal):
        self.session_factory = session_factory
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        db = self.session_factory()
        try:
            recovered = queue.recover_interrupted(db)
            if recovered:
                logger.warning("jobs_recovered_after_restart", extra={"count": recovered})
        finally:
            db.close()

        for lane in LANES:
            thread = threading.Thread(target=self._loop, args=(lane,), name=f"job-worker-{lane}", daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        queue.job_available.set()
        for thread in self._threads:
            thread.join(timeout=timeout)

    def _loop(self, lane: str) -> None:
        while not self._stop.is_set():
            try:
                processed = process_available(lane, self.session_factory)
            except Exception:  # noqa: BLE001 — erro de infraestrutura (ex.: banco travado): tenta de novo
                logger.exception("job_worker_loop_error", extra={"lane": lane})
                processed = 0
            if processed == 0:
                queue.job_available.wait(IDLE_POLL_SECONDS)
                queue.job_available.clear()
