"""Implementação de cada tipo de job. Assinatura comum:

    handler(db, job, report_progress) -> dict | None   (vira job.result)

Exceções viram falha/retry do job (ver app/jobs/worker.py).
"""

import logging
import uuid
from collections.abc import Callable
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.job import Job, JobType
from app.models.segment import Segment
from app.models.transcript import Transcript
from app.models.video import Video
from app.pipeline.ingest import run_ingestion_and_transcription
from app.pipeline.rank import score_and_rank_video
from app.pipeline.render import ClipLayout, RenderRequest, cache_key, render_clip

logger = logging.getLogger(__name__)

ProgressFn = Callable[[float], None]


def handle_ingest(db: Session, job: Job, report_progress: ProgressFn) -> None:
    # O progresso da transcrição já é publicado em video.transcription_progress.
    run_ingestion_and_transcription(job.video_id, db)


def handle_score(db: Session, job: Job, report_progress: ProgressFn) -> dict | None:
    score_and_rank_video(job.video_id, db)
    video = db.get(Video, job.video_id)
    return video.selection_funnel if video else None


def clip_cache_path(segment_id: uuid.UUID, key: str) -> Path:
    return get_settings().clips_dir / f"{segment_id}-{key}.mp4"


def build_render_request(video: Video, segment: Segment, words: list[dict], params: dict) -> RenderRequest:
    layout = ClipLayout(params.get("layout", ClipLayout.VERTICAL.value))
    return RenderRequest(
        video_path=Path(video.file_path),
        start_time=segment.start_time,
        end_time=segment.end_time,
        words=words,
        layout=layout,
        burn_subtitles=params.get("subtitles", "burned") == "burned",
        title=segment.claude_title if params.get("title", True) else None,
    )


def handle_render_clip(db: Session, job: Job, report_progress: ProgressFn) -> dict:
    settings = get_settings()
    video = db.get(Video, job.video_id)
    segment = db.get(Segment, job.segment_id) if job.segment_id else None
    if video is None or segment is None:
        raise ValueError("Vídeo ou segmento não existe mais")
    if not Path(video.file_path).is_file():
        raise FileNotFoundError("Arquivo de vídeo original não encontrado no disco")

    transcript = db.query(Transcript).filter(Transcript.video_id == video.id).one_or_none()
    words = transcript.words if transcript else []
    request = build_render_request(video, segment, words, job.params)

    key = cache_key(request, settings)
    final_path = clip_cache_path(segment.id, key)
    if not final_path.is_file():
        tmp_path = final_path.with_suffix(".partial.mp4")
        render_clip(request, tmp_path, settings, on_progress=report_progress)
        tmp_path.replace(final_path)
    else:
        logger.info("clip_cache_hit", extra={"segment_id": str(segment.id)})

    return {
        "file": final_path.name,
        "layout": request.layout.value,
        "start_time": segment.start_time,
        "end_time": segment.end_time,
    }


HANDLERS: dict[JobType, Callable[[Session, Job, ProgressFn], dict | None]] = {
    JobType.INGEST: handle_ingest,
    JobType.SCORE: handle_score,
    JobType.RENDER_CLIP: handle_render_clip,
}
