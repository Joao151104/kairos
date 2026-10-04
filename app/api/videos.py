import logging
import shutil
import subprocess
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.config import get_settings
from app.database import SessionLocal, get_db
from app.models.segment import Segment, SegmentStatus
from app.models.transcript import Transcript
from app.models.video import Video, VideoStatus
from app.pipeline.clip_export import build_srt, cut_clip, extract_text
from app.pipeline.ingest import run_ingestion_and_transcription
from app.pipeline.rank import score_and_rank_video
from app.pipeline.segment import run_segmentation
from app.schemas.segment import SegmentOut, SegmentTimeUpdate
from app.schemas.transcript import TranscriptOut
from app.schemas.video import VideoDetailOut, VideoOut

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/videos", tags=["videos"])

ALLOWED_EXTENSIONS = {".mp4", ".mov"}
VIDEO_MEDIA_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime"}
TRANSCRIPT_PREVIEW_CHARS = 500


def _get_video_or_404(video_id: uuid.UUID, db: Session) -> Video:
    video = db.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Vídeo não encontrado")
    return video


def _run_ingestion_task(video_id: uuid.UUID) -> None:
    """Background task roda em thread separada da request: precisa da sua própria
    sessão de banco, já que a sessão da request é fechada assim que a resposta sai."""
    db = SessionLocal()
    try:
        run_ingestion_and_transcription(video_id, db)
    finally:
        db.close()


def _run_scoring_task(video_id: uuid.UUID) -> None:
    db = SessionLocal()
    try:
        score_and_rank_video(video_id, db)
    finally:
        db.close()


def _prompt_native_file_picker() -> Path | None:
    """Abre o diálogo nativo de arquivo do macOS (Finder) via AppleScript e
    retorna o caminho absoluto escolhido, ou None se o usuário cancelou.

    Só funciona no macOS com acesso ao WindowServer (ambiente com GUI, ex:
    Terminal.app rodando o uvicorn) — é assim que evitamos copiar o vídeo
    (que pode ter GBs) pra dentro do projeto: o pipeline lê direto do
    caminho original no disco do usuário."""
    script = (
        'POSIX path of (choose file with prompt "Selecione o vídeo do culto" '
        'of type {"mp4", "public.mpeg-4", "mov", "com.apple.quicktime-movie"})'
    )
    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)

    if result.returncode != 0:
        if "-128" in result.stderr:  # usuário clicou em "Cancelar"
            return None
        logger.error("native_file_picker_failed", extra={"stderr": result.stderr.strip()})
        raise HTTPException(status_code=500, detail="Não foi possível abrir o seletor de arquivos do sistema")

    return Path(result.stdout.strip())


@router.post("", response_model=VideoOut, status_code=201)
def upload_video(background_tasks: BackgroundTasks, file: UploadFile, db: Session = Depends(get_db)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400, detail=f"Extensão não suportada: {suffix or '(nenhuma)'}. Envie um .mp4 ou .mov"
        )

    settings = get_settings()
    video_id = uuid.uuid4()
    dest_path = settings.videos_dir / f"{video_id}{suffix}"

    with dest_path.open("wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    video = Video(
        id=video_id,
        filename=file.filename or dest_path.name,
        file_path=str(dest_path),
        status=VideoStatus.UPLOADED,
    )
    db.add(video)
    db.commit()
    db.refresh(video)

    logger.info("video_uploaded", extra={"video_id": str(video_id), "video_filename": video.filename})
    background_tasks.add_task(_run_ingestion_task, video_id)

    return video


@router.get("", response_model=list[VideoOut])
def list_videos(db: Session = Depends(get_db)):
    return db.query(Video).order_by(Video.created_at.desc()).all()


@router.post("/pick", status_code=201)
def pick_video(background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Abre o Finder pro usuário escolher o .mp4/.mov direto de onde ele estiver
    no disco — o vídeo NÃO é copiado pra dentro do projeto, o pipeline lê e
    processa a partir do caminho original."""
    path = _prompt_native_file_picker()
    if path is None:
        return JSONResponse(status_code=200, content={"canceled": True})

    if path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400, detail=f"Extensão não suportada: {path.suffix or '(nenhuma)'}. Escolha um .mp4 ou .mov"
        )
    if not path.is_file():
        raise HTTPException(status_code=400, detail="Arquivo não encontrado no caminho selecionado")

    video_id = uuid.uuid4()
    video = Video(
        id=video_id,
        filename=path.name,
        file_path=str(path),
        status=VideoStatus.UPLOADED,
    )
    db.add(video)
    db.commit()
    db.refresh(video)

    logger.info(
        "video_picked",
        extra={"video_id": str(video_id), "video_filename": video.filename, "source_path": str(path)},
    )
    background_tasks.add_task(_run_ingestion_task, video_id)

    return VideoOut.model_validate(video)


@router.get("/{video_id}", response_model=VideoDetailOut)
def get_video(video_id: uuid.UUID, db: Session = Depends(get_db)):
    video = _get_video_or_404(video_id, db)

    preview = None
    if video.status == VideoStatus.TRANSCRIBED and video.transcript is not None:
        preview = video.transcript.full_text[:TRANSCRIPT_PREVIEW_CHARS]

    return VideoDetailOut(
        **VideoOut.model_validate(video).model_dump(),
        transcript_preview=preview,
        selection_funnel=video.selection_funnel,
    )


@router.delete("/{video_id}", status_code=204)
def delete_video(video_id: uuid.UUID, db: Session = Depends(get_db)):
    """Remove o vídeo e tudo que dependia dele (transcrição, segmentos —
    cascade no model). Só apaga arquivo do disco quando ele está dentro da
    pasta do projeto (upload antigo via multipart); vídeos escolhidos via
    /pick apontam pro arquivo original do usuário e esse nunca é tocado."""
    video = _get_video_or_404(video_id, db)
    settings = get_settings()

    video_path = Path(video.file_path)
    try:
        video_path.resolve().relative_to(settings.videos_dir.resolve())
        if video_path.is_file():
            video_path.unlink()
    except ValueError:
        pass  # fora da pasta do projeto — não mexe no arquivo original

    if video.audio_path:
        audio_path = Path(video.audio_path)
        if audio_path.is_file():
            audio_path.unlink()

    transcript_json_path = settings.transcripts_dir / f"{video_id}.json"
    if transcript_json_path.is_file():
        transcript_json_path.unlink()

    db.delete(video)
    db.commit()
    logger.info("video_deleted", extra={"video_id": str(video_id)})


@router.get("/{video_id}/file")
def get_video_file(video_id: uuid.UUID, db: Session = Depends(get_db)):
    """Serve o arquivo de vídeo original pro player do frontend, direto de onde
    ele está no disco (não necessariamente dentro do projeto — ver /pick).
    FileResponse do Starlette já lida com Range requests, essencial pro
    <video> conseguir dar seek sem baixar o arquivo inteiro."""
    video = _get_video_or_404(video_id, db)
    path = Path(video.file_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo de vídeo não encontrado no disco")
    media_type = VIDEO_MEDIA_TYPES.get(path.suffix.lower(), "video/mp4")
    return FileResponse(path, media_type=media_type, filename=video.filename, content_disposition_type="inline")


@router.get("/{video_id}/transcript", response_model=TranscriptOut)
def get_transcript(video_id: uuid.UUID, db: Session = Depends(get_db)):
    _get_video_or_404(video_id, db)
    transcript = db.query(Transcript).filter(Transcript.video_id == video_id).one_or_none()
    if transcript is None:
        raise HTTPException(status_code=404, detail="Transcrição ainda não disponível para este vídeo")
    return transcript


@router.post("/{video_id}/segment", response_model=list[SegmentOut])
def segment_video(video_id: uuid.UUID, db: Session = Depends(get_db)):
    _get_video_or_404(video_id, db)
    try:
        segments = run_segmentation(video_id, db)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return segments


@router.post("/{video_id}/score", status_code=202)
def score_video(video_id: uuid.UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    _get_video_or_404(video_id, db)
    pending_count = (
        db.query(Segment).filter(Segment.video_id == video_id, Segment.status == SegmentStatus.PENDING_SCORING).count()
    )
    if pending_count == 0:
        raise HTTPException(status_code=409, detail="Nenhum segmento pendente de scoring para este vídeo")

    background_tasks.add_task(_run_scoring_task, video_id)
    return {"detail": "Scoring iniciado", "pending_segments": pending_count}


@router.get("/{video_id}/segments", response_model=list[SegmentOut])
def list_segments(
    video_id: uuid.UUID,
    status: SegmentStatus | None = Query(default=None),
    db: Session = Depends(get_db),
):
    _get_video_or_404(video_id, db)
    query = db.query(Segment).filter(Segment.video_id == video_id)
    if status is not None:
        query = query.filter(Segment.status == status)
    return query.order_by(
        Segment.claude_score.desc().nulls_last(),
        Segment.local_score.desc().nulls_last(),
    ).all()


@router.patch("/{video_id}/segments/{segment_id}", response_model=SegmentOut)
def update_segment_time(
    video_id: uuid.UUID,
    segment_id: uuid.UUID,
    payload: SegmentTimeUpdate,
    db: Session = Depends(get_db),
):
    """Ajuste fino manual de início/fim do segmento — usado pelos botões de
    nudge (-1s/+1s/-5s/+5s) no frontend. Recalcula também o texto exibido
    (a partir das palavras da transcrição dentro do novo intervalo), senão o
    card continuaria mostrando a transcrição do recorte antigo. Afeta na hora
    o preview, o corte .mp4 e a legenda .srt, já que todos leem
    start_time/end_time direto do segmento."""
    video = _get_video_or_404(video_id, db)
    segment = _get_segment_or_404(video_id, segment_id, db)

    if payload.end_time <= payload.start_time:
        raise HTTPException(status_code=400, detail="end_time precisa ser maior que start_time")
    if video.duration_seconds is not None and payload.end_time > video.duration_seconds:
        raise HTTPException(status_code=400, detail="end_time não pode passar da duração do vídeo")

    segment.start_time = payload.start_time
    segment.end_time = payload.end_time

    transcript = db.query(Transcript).filter(Transcript.video_id == video_id).one_or_none()
    if transcript is not None:
        new_text = extract_text(transcript.words, payload.start_time, payload.end_time)
        if new_text:
            segment.text = new_text

    db.commit()
    db.refresh(segment)
    return segment


def _get_segment_or_404(video_id: uuid.UUID, segment_id: uuid.UUID, db: Session) -> Segment:
    segment = db.query(Segment).filter(Segment.id == segment_id, Segment.video_id == video_id).one_or_none()
    if segment is None:
        raise HTTPException(status_code=404, detail="Segmento não encontrado")
    return segment


def _clip_filename_stem(video: Video, segment: Segment) -> str:
    def tc(seconds: float) -> str:
        m, s = divmod(int(seconds), 60)
        return f"{m}m{s:02d}s"

    stem = Path(video.filename).stem
    return f"{stem}_{tc(segment.start_time)}-{tc(segment.end_time)}"


@router.get("/{video_id}/segments/{segment_id}/clip")
def get_segment_clip(video_id: uuid.UUID, segment_id: uuid.UUID, db: Session = Depends(get_db)):
    """Corta e devolve o trecho do vídeo original correspondente a esse
    segmento, pronto pra jogar direto no editor. O arquivo é gerado sob
    demanda em um temp file e apagado assim que a resposta termina de ser
    enviada."""
    video = _get_video_or_404(video_id, db)
    segment = _get_segment_or_404(video_id, segment_id, db)

    video_path = Path(video.file_path)
    if not video_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo de vídeo não encontrado no disco")

    try:
        clip_path = cut_clip(video_path, segment.start_time, segment.end_time)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    filename = f"{_clip_filename_stem(video, segment)}.mp4"
    return FileResponse(
        clip_path,
        media_type="video/mp4",
        filename=filename,
        background=BackgroundTask(clip_path.unlink, missing_ok=True),
        headers={"Cache-Control": "no-store"},
    )


@router.get("/{video_id}/segments/{segment_id}/subtitle.srt")
def get_segment_subtitle(video_id: uuid.UUID, segment_id: uuid.UUID, db: Session = Depends(get_db)):
    """Legenda .srt do trecho, com timestamps já realinhados pra começar em 0
    (mesma referência de tempo do clipe cortado em /clip), pronta pra
    carregar junto no editor."""
    video = _get_video_or_404(video_id, db)
    segment = _get_segment_or_404(video_id, segment_id, db)

    transcript = db.query(Transcript).filter(Transcript.video_id == video_id).one_or_none()
    if transcript is None:
        raise HTTPException(status_code=404, detail="Transcrição não disponível para este vídeo")

    srt_content = build_srt(transcript.words, segment.start_time, segment.end_time)
    filename = f"{_clip_filename_stem(video, segment)}.srt"
    return Response(
        content=srt_content,
        media_type="application/x-subrip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
