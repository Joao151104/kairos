"""Regras de negócio de vídeos, segmentos e cortes."""

import logging
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.config import get_settings
from app.jobs import queue
from app.models.job import Job, JobType
from app.models.segment import Segment, SegmentStatus
from app.models.transcript import Transcript
from app.models.video import Video, VideoStatus
from app.pipeline.clip_export import extract_text

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".mp4", ".mov"}


class ServiceError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def native_picker_available() -> bool:
    return sys.platform == "darwin"


def _validate_extension(name: str) -> str:
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ServiceError(f"Extensão não suportada: {suffix or '(nenhuma)'}. Use um .mp4 ou .mov")
    return suffix


def _register_video(db: Session, *, video_id: uuid.UUID, filename: str, file_path: Path) -> Video:
    video = Video(id=video_id, filename=filename, file_path=str(file_path), status=VideoStatus.UPLOADED)
    db.add(video)
    db.commit()
    db.refresh(video)
    queue.enqueue(db, JobType.INGEST, video.id)
    return video


def new_upload_destination(filename: str) -> tuple[uuid.UUID, Path]:
    suffix = _validate_extension(filename)
    video_id = uuid.uuid4()
    return video_id, get_settings().videos_dir / f"{video_id}{suffix}"


def register_upload(db: Session, *, video_id: uuid.UUID, filename: str, path: Path) -> Video:
    logger.info("video_uploaded", extra={"video_id": str(video_id), "video_filename": filename})
    return _register_video(db, video_id=video_id, filename=filename or path.name, file_path=path)


def create_from_upload(db: Session, filename: str, stream: BinaryIO) -> Video:
    video_id, dest_path = new_upload_destination(filename)
    with dest_path.open("wb") as buffer:
        shutil.copyfileobj(stream, buffer)
    return register_upload(db, video_id=video_id, filename=filename, path=dest_path)


def retry_ingest(db: Session, video: Video) -> Job:
    if video.status != VideoStatus.FAILED:
        raise ServiceError("Só dá para reprocessar um vídeo cuja ingestão falhou", status_code=409)
    if not Path(video.file_path).is_file():
        raise ServiceError("O arquivo de vídeo não está mais no disco", status_code=410)
    video.status = VideoStatus.UPLOADED
    video.error_message = None
    video.transcription_progress = None
    db.commit()
    return queue.enqueue(db, JobType.INGEST, video.id)


def prompt_native_file_picker() -> Path | None:
    # o vídeo não é copiado, o pipeline lê do caminho original
    if not native_picker_available():
        raise ServiceError("O seletor nativo só existe no macOS, use o upload.", status_code=501)
    script = (
        'POSIX path of (choose file with prompt "Selecione o vídeo do culto" '
        'of type {"mp4", "public.mpeg-4", "mov", "com.apple.quicktime-movie"})'
    )
    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if result.returncode != 0:
        if "-128" in result.stderr:  # cancelado
            return None
        logger.error("native_file_picker_failed", extra={"stderr": result.stderr.strip()})
        raise ServiceError("Não foi possível abrir o seletor de arquivos do sistema", status_code=500)
    return Path(result.stdout.strip())


def create_from_path(db: Session, path: Path) -> Video:
    _validate_extension(path.name)
    if not path.is_file():
        raise ServiceError("Arquivo não encontrado no caminho selecionado")
    video_id = uuid.uuid4()
    logger.info("video_picked", extra={"video_id": str(video_id), "source_path": str(path)})
    return _register_video(db, video_id=video_id, filename=path.name, file_path=path)


def delete_video(db: Session, video: Video) -> None:
    # só apaga o arquivo original se ele veio por upload
    settings = get_settings()

    video_path = Path(video.file_path)
    if video_path.resolve().is_relative_to(settings.videos_dir.resolve()):
        video_path.unlink(missing_ok=True)
    if video.audio_path:
        Path(video.audio_path).unlink(missing_ok=True)
    (settings.transcripts_dir / f"{video.id}.json").unlink(missing_ok=True)
    for segment in video.segments:
        for cached in settings.clips_dir.glob(f"{segment.id}-*.mp4"):
            cached.unlink(missing_ok=True)

    video_id = video.id
    db.delete(video)
    db.commit()
    logger.info("video_deleted", extra={"video_id": str(video_id)})


def request_scoring(db: Session, video: Video) -> tuple[Job, int]:
    pending = (
        db.query(Segment).filter(Segment.video_id == video.id, Segment.status == SegmentStatus.PENDING_SCORING).count()
    )
    if pending == 0:
        raise ServiceError("Nenhum segmento pendente de scoring para este vídeo", status_code=409)
    return queue.enqueue(db, JobType.SCORE, video.id), pending


def update_segment_time(db: Session, video: Video, segment: Segment, start_time: float, end_time: float) -> Segment:
    if end_time <= start_time:
        raise ServiceError("end_time precisa ser maior que start_time")
    if video.duration_seconds is not None and end_time > video.duration_seconds:
        raise ServiceError("end_time não pode passar da duração do vídeo")

    segment.start_time = start_time
    segment.end_time = end_time
    transcript = db.query(Transcript).filter(Transcript.video_id == video.id).one_or_none()
    if transcript is not None:
        new_text = extract_text(transcript.words, start_time, end_time)
        if new_text:
            segment.text = new_text
    db.commit()
    db.refresh(segment)
    return segment


def request_render(db: Session, video: Video, segment: Segment, params: dict) -> Job:
    if video.status != VideoStatus.TRANSCRIBED:
        raise ServiceError("O vídeo ainda não terminou de ser transcrito", status_code=409)
    # start/end nos params: depois de um nudge o job não é reaproveitado
    params = {**params, "start_time": segment.start_time, "end_time": segment.end_time}
    return queue.enqueue(db, JobType.RENDER_CLIP, video.id, segment_id=segment.id, params=params)
