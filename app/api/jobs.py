import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.job import Job, JobStatus, JobType
from app.models.segment import Segment
from app.models.video import Video
from app.schemas.job import JobOut
from app.services.video_service import native_picker_available

router = APIRouter(tags=["jobs"])


@router.get("/system")
def system_info():
    """O que este ambiente suporta — o front usa para escolher entre o
    seletor nativo do macOS e o upload pelo navegador."""
    return {"native_picker": native_picker_available()}


def _get_job_or_404(job_id: uuid.UUID, db: Session) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job não encontrado")
    return job


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(
    video_id: uuid.UUID | None = Query(default=None),
    type: JobType | None = Query(default=None),
    status: JobStatus | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = select(Job).order_by(Job.created_at.desc()).limit(limit)
    if video_id:
        query = query.where(Job.video_id == video_id)
    if type:
        query = query.where(Job.type == type)
    if status:
        query = query.where(Job.status == status)
    return db.scalars(query).all()


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, db: Session = Depends(get_db)):
    return _get_job_or_404(job_id, db)


def _download_name(video: Video | None, segment: Segment | None, layout: str) -> str:
    stem = Path(video.filename).stem if video else "corte"
    if segment and segment.claude_title:
        slug = re.sub(r"[^\w\- ]", "", segment.claude_title).strip().replace(" ", "_")[:40]
        stem = f"{stem}_{segment.claude_rank or ''}_{slug}".rstrip("_")
    return f"{stem}_{layout}.mp4"


@router.get("/jobs/{job_id}/download")
def download_job_result(job_id: uuid.UUID, db: Session = Depends(get_db)):
    job = _get_job_or_404(job_id, db)
    if job.type != JobType.RENDER_CLIP or job.status != JobStatus.SUCCEEDED or not job.result:
        raise HTTPException(status_code=409, detail="Este job não tem um arquivo pronto para download")

    path = get_settings().clips_dir / job.result["file"]
    if not path.is_file():
        raise HTTPException(status_code=410, detail="O arquivo expirou — peça a renderização de novo")

    segment = db.get(Segment, job.segment_id) if job.segment_id else None
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=_download_name(job.video, segment, job.result.get("layout", "clip")),
    )
