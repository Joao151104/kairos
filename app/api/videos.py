import uuid
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy import func
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.database import get_db
from app.models.segment import Segment, SegmentStatus
from app.models.transcript import Transcript
from app.models.video import Video, VideoStatus
from app.pipeline.clip_export import build_srt, cut_clip
from app.pipeline.segment import run_segmentation
from app.schemas.job import JobOut, RenderIn
from app.schemas.segment import SegmentOut, SegmentTimeUpdate
from app.schemas.transcript import TranscriptOut
from app.schemas.video import VideoDetailOut, VideoOut
from app.services import video_service
from app.services.video_service import ServiceError

router = APIRouter(prefix="/videos", tags=["videos"])

VIDEO_MEDIA_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime"}
TRANSCRIPT_PREVIEW_CHARS = 500


def _http(exc: ServiceError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


def get_video_or_404(video_id: uuid.UUID, db: Session = Depends(get_db)) -> Video:
    video = db.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Vídeo não encontrado")
    return video


def get_segment_or_404(
    segment_id: uuid.UUID, video: Video = Depends(get_video_or_404), db: Session = Depends(get_db)
) -> Segment:
    segment = db.query(Segment).filter(Segment.id == segment_id, Segment.video_id == video.id).one_or_none()
    if segment is None:
        raise HTTPException(status_code=404, detail="Segmento não encontrado")
    return segment


def _clip_filename_stem(video: Video, segment: Segment) -> str:
    def tc(seconds: float) -> str:
        m, s = divmod(int(seconds), 60)
        return f"{m}m{s:02d}s"

    return f"{Path(video.filename).stem}_{tc(segment.start_time)}-{tc(segment.end_time)}"


# ---------------------------------------------------------------- vídeos


@router.post("", response_model=VideoOut, status_code=201)
def upload_video(file: UploadFile, db: Session = Depends(get_db)):
    try:
        return video_service.create_from_upload(db, file.filename or "", file.file)
    except ServiceError as exc:
        raise _http(exc) from exc


@router.post("/upload", response_model=VideoOut, status_code=201)
async def upload_video_stream(
    request: Request,
    x_filename: str = Header(description="Nome original do arquivo (URL-encoded)"),
    db: Session = Depends(get_db),
):
    """Upload com o arquivo cru no corpo (sem multipart): grava direto no disco à
    medida que chega. Para vídeos de GBs, o multipart obrigava o servidor a
    decodificar e copiar tudo de novo depois do envio — minutos com a CPU em 100%."""
    filename = unquote(x_filename)
    try:
        video_id, dest = video_service.new_upload_destination(filename)
    except ServiceError as exc:
        raise _http(exc) from exc
    try:
        with dest.open("wb") as out:
            async for chunk in request.stream():
                await run_in_threadpool(out.write, chunk)
    except BaseException:
        dest.unlink(missing_ok=True)  # upload interrompido: não deixa arquivo pela metade
        raise
    return await run_in_threadpool(video_service.register_upload, db, video_id=video_id, filename=filename, path=dest)


@router.get("", response_model=list[VideoOut])
def list_videos(db: Session = Depends(get_db)):
    return db.query(Video).order_by(Video.created_at.desc()).all()


@router.post("/pick", status_code=201)
def pick_video(db: Session = Depends(get_db)):
    """Abre o Finder (macOS) e registra o vídeo escolhido sem copiá-lo."""
    try:
        path = video_service.prompt_native_file_picker()
        if path is None:
            return JSONResponse(status_code=200, content={"canceled": True})
        return VideoOut.model_validate(video_service.create_from_path(db, path))
    except ServiceError as exc:
        raise _http(exc) from exc


@router.get("/{video_id}", response_model=VideoDetailOut)
def get_video(video: Video = Depends(get_video_or_404)):
    preview = None
    if video.status == VideoStatus.TRANSCRIBED and video.transcript is not None:
        preview = video.transcript.full_text[:TRANSCRIPT_PREVIEW_CHARS]
    return VideoDetailOut(
        **VideoOut.model_validate(video).model_dump(),
        transcript_preview=preview,
        selection_funnel=video.selection_funnel,
        pipeline_metrics=video.pipeline_metrics,
    )


@router.delete("/{video_id}", status_code=204)
def delete_video(video: Video = Depends(get_video_or_404), db: Session = Depends(get_db)):
    video_service.delete_video(db, video)


@router.get("/{video_id}/file")
def get_video_file(video: Video = Depends(get_video_or_404)):
    """Arquivo original para o player (FileResponse suporta Range requests,
    essencial para o <video> dar seek sem baixar tudo)."""
    path = Path(video.file_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo de vídeo não encontrado no disco")
    media_type = VIDEO_MEDIA_TYPES.get(path.suffix.lower(), "video/mp4")
    return FileResponse(path, media_type=media_type, filename=video.filename, content_disposition_type="inline")


@router.get("/{video_id}/transcript", response_model=TranscriptOut)
def get_transcript(video: Video = Depends(get_video_or_404)):
    if video.transcript is None:
        raise HTTPException(status_code=404, detail="Transcrição ainda não disponível para este vídeo")
    return video.transcript


# ---------------------------------------------------------------- segmentos e funil


@router.post("/{video_id}/ingest", response_model=JobOut, status_code=202)
def retry_ingest(video: Video = Depends(get_video_or_404), db: Session = Depends(get_db)):
    try:
        return video_service.retry_ingest(db, video)
    except ServiceError as exc:
        raise _http(exc) from exc


@router.post("/{video_id}/segment", response_model=list[SegmentOut])
def segment_video(video: Video = Depends(get_video_or_404), db: Session = Depends(get_db)):
    try:
        return run_segmentation(video.id, db)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{video_id}/score", status_code=202)
def score_video(video: Video = Depends(get_video_or_404), db: Session = Depends(get_db)):
    try:
        job, pending = video_service.request_scoring(db, video)
    except ServiceError as exc:
        raise _http(exc) from exc
    return {"detail": "Scoring iniciado", "pending_segments": pending, "job": JobOut.model_validate(job)}


@router.get("/{video_id}/segments", response_model=list[SegmentOut])
def list_segments(
    video: Video = Depends(get_video_or_404),
    status: SegmentStatus | None = Query(default=None),
    db: Session = Depends(get_db),
):
    query = db.query(Segment).filter(Segment.video_id == video.id)
    if status is not None:
        query = query.filter(Segment.status == status)
    return query.order_by(Segment.claude_score.desc().nulls_last(), Segment.local_score.desc().nulls_last()).all()


@router.patch("/{video_id}/segments/{segment_id}", response_model=SegmentOut)
def update_segment_time(
    payload: SegmentTimeUpdate,
    video: Video = Depends(get_video_or_404),
    segment: Segment = Depends(get_segment_or_404),
    db: Session = Depends(get_db),
):
    try:
        return video_service.update_segment_time(db, video, segment, payload.start_time, payload.end_time)
    except ServiceError as exc:
        raise _http(exc) from exc


@router.get("/{video_id}/funnel")
def get_funnel(video: Video = Depends(get_video_or_404), db: Session = Depends(get_db)):
    """Tudo que a tela "Como os cortes foram escolhidos" precisa: contagens por
    etapa, por que os segmentos foram descartados, tempos/custo e o detalhe
    dos cortes finais."""
    # Alguns motivos carregam o id do segmento "vencedor" (ex.: redundant_with:<uuid>):
    # agrupa pelo prefixo.
    reasons: Counter[str] = Counter()
    rows = (
        db.query(Segment.rejection_reason, func.count())
        .filter(Segment.video_id == video.id, Segment.rejection_reason.is_not(None))
        .group_by(Segment.rejection_reason)
        .all()
    )
    for reason, count in rows:
        reasons[reason.split(":", 1)[0]] += count
    selected = (
        db.query(Segment)
        .filter(Segment.video_id == video.id, Segment.status == SegmentStatus.SELECTED)
        .order_by(Segment.claude_rank.asc().nulls_last())
        .all()
    )
    return {
        "funnel": video.selection_funnel,
        "rejection_reasons": dict(reasons.most_common()),
        "metrics": video.pipeline_metrics,
        "duration_seconds": video.duration_seconds,
        "selected": [SegmentOut.model_validate(s) for s in selected],
    }


# ---------------------------------------------------------------- exportação


@router.post("/{video_id}/segments/{segment_id}/renders", response_model=JobOut, status_code=202)
def render_segment(
    payload: RenderIn,
    video: Video = Depends(get_video_or_404),
    segment: Segment = Depends(get_segment_or_404),
    db: Session = Depends(get_db),
):
    """Enfileira a renderização do corte (vertical 9:16 com legenda queimada por
    padrão). Acompanhe por GET /jobs/{id}; baixe por GET /jobs/{id}/download."""
    try:
        return video_service.request_render(db, video, segment, payload.model_dump(mode="json"))
    except ServiceError as exc:
        raise _http(exc) from exc


@router.get("/{video_id}/segments/{segment_id}/clip")
def get_segment_clip(video: Video = Depends(get_video_or_404), segment: Segment = Depends(get_segment_or_404)):
    """Corte rápido no formato original, sem legenda (só ffmpeg, síncrono) —
    para quem vai editar o trecho em outro programa."""
    video_path = Path(video.file_path)
    if not video_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo de vídeo não encontrado no disco")
    try:
        clip_path = cut_clip(video_path, segment.start_time, segment.end_time)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return FileResponse(
        clip_path,
        media_type="video/mp4",
        filename=f"{_clip_filename_stem(video, segment)}.mp4",
        background=BackgroundTask(clip_path.unlink, missing_ok=True),
        headers={"Cache-Control": "no-store"},
    )


@router.get("/{video_id}/segments/{segment_id}/subtitle.srt")
def get_segment_subtitle(
    video: Video = Depends(get_video_or_404),
    segment: Segment = Depends(get_segment_or_404),
    db: Session = Depends(get_db),
):
    """Legenda .srt do trecho, realinhada para começar em 0 (mesma referência do /clip)."""
    transcript = db.query(Transcript).filter(Transcript.video_id == video.id).one_or_none()
    if transcript is None:
        raise HTTPException(status_code=404, detail="Transcrição não disponível para este vídeo")
    filename = f"{_clip_filename_stem(video, segment)}.srt"
    return Response(
        content=build_srt(transcript.words, segment.start_time, segment.end_time),
        media_type="application/x-subrip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )
