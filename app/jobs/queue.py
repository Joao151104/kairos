"""Fila de jobs persistente em SQLite (sem Redis/Celery: app de único usuário,
rodando local). Garantias:

- `claim_next` é atômico (`UPDATE ... WHERE id = (SELECT ...) RETURNING`), então
  vários workers nunca pegam o mesmo job;
- `recover_interrupted` devolve para a fila o que estava rodando quando o
  processo morreu (ou marca como falho se já esgotou as tentativas);
- `enqueue` deduplica: pedir o mesmo trabalho duas vezes devolve o job existente.
"""

import threading
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.job import Job, JobStatus, JobType

LANE_BY_TYPE = {
    JobType.INGEST: "pipeline",
    JobType.SCORE: "pipeline",
    JobType.RENDER_CLIP: "render",
}

MAX_ATTEMPTS_BY_TYPE = {
    JobType.INGEST: 1,  # falha de transcrição costuma ser determinística e custa caro repetir
    JobType.SCORE: 1,  # retentar no meio do funil deixaria segmentos em estado parcial
    JobType.RENDER_CLIP: 2,
}

ACTIVE_STATUSES = (JobStatus.QUEUED, JobStatus.RUNNING)

# Acordado a cada enqueue, para o worker não esperar o próximo ciclo de polling.
job_available = threading.Event()


def _now() -> datetime:
    return datetime.now(UTC)


def enqueue(
    db: Session,
    job_type: JobType,
    video_id: uuid.UUID,
    *,
    segment_id: uuid.UUID | None = None,
    params: dict | None = None,
) -> Job:
    params = params or {}
    existing = db.scalars(
        select(Job).where(
            Job.type == job_type,
            Job.video_id == video_id,
            Job.segment_id == segment_id if segment_id else Job.segment_id.is_(None),
            Job.status.in_(ACTIVE_STATUSES),
        )
    ).all()
    for job in existing:
        if job.params == params:
            return job

    job = Job(
        type=job_type,
        lane=LANE_BY_TYPE[job_type],
        video_id=video_id,
        segment_id=segment_id,
        params=params,
        status=JobStatus.QUEUED,
        max_attempts=MAX_ATTEMPTS_BY_TYPE[job_type],
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    job_available.set()
    return job


def claim_next(db: Session, lane: str) -> Job | None:
    oldest_queued = (
        select(Job.id)
        .where(Job.lane == lane, Job.status == JobStatus.QUEUED)
        .order_by(Job.created_at, Job.id)
        .limit(1)
        .scalar_subquery()
    )
    claimed_id = db.execute(
        update(Job)
        .where(Job.id == oldest_queued, Job.status == JobStatus.QUEUED)
        .values(status=JobStatus.RUNNING, started_at=_now(), attempts=Job.attempts + 1, progress=0.0)
        .returning(Job.id)
    ).scalar_one_or_none()
    db.commit()
    return db.get(Job, claimed_id) if claimed_id else None


def mark_succeeded(db: Session, job: Job, result: dict | None = None) -> None:
    job.status = JobStatus.SUCCEEDED
    job.progress = 1.0
    job.result = result
    job.error = None
    job.finished_at = _now()
    db.commit()


def mark_failed_or_retry(db: Session, job: Job, error: str) -> None:
    job.error = error[:4000]
    if job.attempts < job.max_attempts:
        job.status = JobStatus.QUEUED
        job.progress = None
        job_available.set()
    else:
        job.status = JobStatus.FAILED
        job.finished_at = _now()
    db.commit()


def recover_interrupted(db: Session) -> int:
    """Chamado na subida do worker: tudo que estava RUNNING é de um processo
    que morreu no meio."""
    interrupted = db.scalars(select(Job).where(Job.status == JobStatus.RUNNING)).all()
    for job in interrupted:
        mark_failed_or_retry(db, job, "Interrompido: o app foi fechado durante o processamento")
    return len(interrupted)


def latest_job(db: Session, video_id: uuid.UUID, job_type: JobType) -> Job | None:
    return db.scalars(
        select(Job).where(Job.video_id == video_id, Job.type == job_type).order_by(Job.created_at.desc()).limit(1)
    ).first()
